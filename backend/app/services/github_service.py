"""GitHub sync service: staging import only, never overwrites official data."""
from __future__ import annotations

import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import GithubRepository, SyncChange, SyncHistory
from app.observability import log_event
from app.services.importer import import_corpus

MAIN_BRANCHES = {"main", "master", "trunk"}


class SyncError(RuntimeError):
    """Raised when a remote refresh fails; official data stays untouched."""


def _run_git(*args: str, cwd: Path | None = None) -> str:
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=str(cwd) if cwd else None,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=600,
        )
    except FileNotFoundError as exc:  # git not installed
        raise SyncError("git executable not found on PATH") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip().splitlines()
        raise SyncError(detail[-1] if detail else f"git {' '.join(args)} failed") from exc
    return completed.stdout.strip()


def staging_dir_for(repo: GithubRepository) -> Path:
    slug = repo.full_name.replace("/", "__").replace("\\", "__")
    return settings.github_staging_path / slug


def _is_remote(url: str) -> bool:
    if url.startswith(("http://", "https://", "git@", "ssh://")):
        return True
    if url.startswith("file://"):
        from urllib.parse import unquote, urlparse

        raw = unquote(urlparse(url).path)
        if len(raw) > 2 and raw[0] == "/" and raw[2] == ":":
            raw = raw[1:]
        return Path(raw).exists()
    return False


def refresh_from_remote(repo: GithubRepository, target: Path | None = None) -> str | None:
    """Clone or fast-forward the staging copy of `repo.url`.

    Returns the checked-out commit sha, or None when the repository has no real
    remote (the internal `local/corpus` sentinel or a plain local directory);
    callers then import that path directly, as before.
    """
    if (repo.role or "").lower() == "local" or not _is_remote(repo.url):
        return None
    target = Path(target or staging_dir_for(repo))
    target.parent.mkdir(parents=True, exist_ok=True)
    if (target / ".git").is_dir():
        _run_git("fetch", "--depth", "1", "origin", repo.branch, cwd=target)
        _run_git("reset", "--hard", "FETCH_HEAD", cwd=target)
        _run_git("clean", "-fd", cwd=target)
    else:
        _run_git("clone", "--depth", "1", "--branch", repo.branch, repo.url, str(target))
    return _run_git("rev-parse", "HEAD", cwd=target)



@dataclass
class SyncReport:
    repository: str
    branch: str
    commit: str | None
    changes: list[dict[str, Any]]
    protected: bool = True
    official_overwritten: bool = False
    blocked: bool = False
    # ``base_commit`` is the commit the sync started from (the previously synced
    # commit unless the caller pinned one); ``head_commit`` is the commit that is
    # recorded for the import. Both are also persisted in ``summary_json``.
    base_commit: str | None = None
    head_commit: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def register_repository(
    db: Session, name: str, url: str, branch: str = "main", role: str = "staging"
) -> GithubRepository:
    row = db.scalar(select(GithubRepository).where(GithubRepository.full_name == name))
    if row is None:
        row = GithubRepository(name=name, full_name=name, url=url, branch=branch, role=role)
        db.add(row)
        db.flush()
    return row


def list_repositories(db: Session) -> list[GithubRepository]:
    return list(db.scalars(select(GithubRepository).order_by(GithubRepository.id)))


def list_syncs(db: Session) -> list[SyncHistory]:
    return list(db.scalars(select(SyncHistory).order_by(SyncHistory.id.desc()).limit(100)))


def sync_repository(
    db: Session,
    repo: GithubRepository,
    local_path: Path | str | None = None,
    dry_run: bool = False,
    *,
    base_commit: str | None = None,
    head_commit: str | None = None,
) -> SyncReport:
    """GitHub content is staged into a separate directory; official data is protected.

    Default branches of repositories marked `official` are refused outright.
    Staged imports are additive: existing official questions/papers are never
    deleted or overwritten by this service.

    Args:
        db: Active session; the caller owns commit/rollback.
        repo: Repository row to synchronise.
        local_path: Explicit staging directory; defaults to the staging path.
        dry_run: Import nothing, only report what would happen.
        base_commit: Commit the sync starts from; defaults to
            ``repo.last_sync_commit``. Recorded in the report and history.
        head_commit: Commit to record for this import. When supplied it is also
            stored as ``repo.last_sync_commit`` (the working tree is *not*
            rewritten, so a pinned commit never damages the staging copy).

    Returns:
        The sync report with ``base_commit``/``head_commit`` filled in.
    """
    if repo.branch in MAIN_BRANCHES and repo.role.lower() == "official":
        report = SyncReport(
            repository=repo.full_name,
            branch=repo.branch,
            commit=repo.last_sync_commit,
            changes=[],
            protected=True,
            blocked=True,
            base_commit=base_commit or repo.last_sync_commit,
            head_commit=repo.last_sync_commit,
        )
        history = SyncHistory(
            repository_id=repo.id,
            status="blocked",
            commit_sha=repo.last_sync_commit,
            started_at=datetime.now(),
            finished_at=datetime.now(),
            summary_json=report.as_dict(),
        )
        db.add(history)
        log_event("WARN", "github_sync_blocked", db, repository=repo.full_name, branch=repo.branch)
        return report

    source = Path(local_path) if local_path else staging_dir_for(repo)
    source.mkdir(parents=True, exist_ok=True)
    history = SyncHistory(repository_id=repo.id, status="running", started_at=datetime.now())
    db.add(history)
    db.flush()
    changes: list[dict[str, Any]] = []
    try:
        if local_path is None:
            commit = refresh_from_remote(repo, source)
            if commit:
                changes.append(
                    {
                        "path": str(source),
                        "change_type": "fetch",
                        "status": "success",
                        "details": {"commit": commit, "branch": repo.branch},
                    }
                )
                repo.last_sync_commit = commit
        if not dry_run:
            result = import_corpus(source, db=db)
            changes.append(
                {
                    "path": str(source),
                    "change_type": "staging_import",
                    "status": "success",
                    "details": result,
                }
            )
            repo.last_sync_at = datetime.now()
        resolved_head = head_commit or repo.last_sync_commit
        if head_commit:
            repo.last_sync_commit = head_commit
        report = SyncReport(
            repository=repo.full_name,
            branch=repo.branch,
            commit=resolved_head,
            changes=changes,
            protected=True,
            official_overwritten=False,
            base_commit=base_commit or repo.last_sync_commit,
            head_commit=resolved_head,
        )
        history.commit_sha = resolved_head
        history.status = "success" if not dry_run else "dry_run"
        history.summary_json = report.as_dict()
        history.finished_at = datetime.now()
        db.flush()
        for change in changes:
            db.add(
                SyncChange(
                    history_id=history.id,
                    path=change["path"],
                    change_type=change["change_type"],
                    status=change["status"],
                    details_json=change.get("details"),
                )
            )
        log_event("INFO", "github_sync", db, repository=repo.full_name, protected=True, dry_run=dry_run)
        return report
    except Exception as exc:
        history.status = "failed"
        history.error = str(exc)
        history.finished_at = datetime.now()
        db.flush()
        raise
