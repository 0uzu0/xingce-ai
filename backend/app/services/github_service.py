"""GitHub sync service: staging import only, never overwrites official data."""
from __future__ import annotations

import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.models import GithubRepository, SourceFile, SyncChange, SyncHistory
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
    # Human-readable explanation for a blocked/protected run, surfaced by the UI.
    reason: str | None = None
    # ``base_commit`` is the commit the sync started from (the previously synced
    # commit unless the caller pinned one); ``head_commit`` is the commit that is
    # recorded for the import. Both are also persisted in ``summary_json``.
    base_commit: str | None = None
    head_commit: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def register_repository(
    db: Session,
    name: str,
    url: str,
    branch: str = "main",
    role: str = "staging",
    *,
    parent_repository_id: int | None = None,
    upstream_full_name: str | None = None,
    auto_sync_enabled: bool | None = None,
    sync_interval_minutes: int | None = None,
    source_dir: str | None = None,
) -> GithubRepository:
    """Register a repository once; lineage/schedule apply on creation only.

    An existing row is returned untouched so repeated ``POST /admin/sync``
    calls stay idempotent and never silently rewrite a configured schedule;
    ``PATCH /admin/repos/{id}`` is the explicit way to change those fields.

    ``source_dir`` is persisted in ``config_json`` so a later *scheduled* sync
    can reuse the same local corpus path without the original request payload.
    """
    row = db.scalar(select(GithubRepository).where(GithubRepository.full_name == name))
    if row is None:
        row = GithubRepository(
            name=name,
            full_name=name,
            url=url,
            branch=branch,
            role=role,
            parent_repository_id=parent_repository_id,
            upstream_full_name=upstream_full_name,
        )
        if auto_sync_enabled is not None:
            row.auto_sync_enabled = bool(auto_sync_enabled)
        if sync_interval_minutes is not None:
            row.sync_interval_minutes = int(sync_interval_minutes)
        if source_dir:
            row.config_json = {"source_dir": str(source_dir)}
        db.add(row)
        db.flush()
    return row


def update_repository(db: Session, repo: GithubRepository, **changes: Any) -> GithubRepository:
    """Apply a partial settings update to one repository row.

    Args:
        db: Active session; the caller owns commit/rollback.
        repo: Repository to update.
        **changes: Any of ``branch``/``role``/``enabled``/``upstream_full_name``/
            ``parent_repository_id``/``auto_sync_enabled``/``sync_interval_minutes``.

    Returns:
        The updated repository row.

    Raises:
        BadRequestError: on a self-referencing parent, a missing parent row or
            a non-positive interval.
    """
    from app.errors import BadRequestError

    parent_id = changes.get("parent_repository_id")
    if parent_id is not None:
        parent_id = int(parent_id)
        if parent_id == int(repo.id):
            raise BadRequestError("a repository cannot be its own parent")
        parent = db.get(GithubRepository, parent_id)
        if parent is None:
            raise BadRequestError(f"parent repository {parent_id} not found")
    interval = changes.get("sync_interval_minutes")
    if interval is not None and int(interval) <= 0:
        raise BadRequestError("sync_interval_minutes must be positive")
    for key, value in changes.items():
        if value is not None and hasattr(repo, key):
            setattr(repo, key, value)
    db.flush()
    return repo


def list_repositories(db: Session, *, include_archived: bool = False) -> list[GithubRepository]:
    """List registered repositories, newest rows last.

    Archived rows are hidden by default: ``DELETE /admin/repos/{id}`` keeps the
    row (sync history and source files stay addressable) and
    ``include_archived=true`` is the explicit way to list them again.
    """
    stmt = select(GithubRepository).order_by(GithubRepository.id)
    if not include_archived:
        stmt = stmt.where(GithubRepository.is_archived.is_(False))
    return list(db.scalars(stmt))


def archive_repository(db: Session, repo: GithubRepository) -> GithubRepository:
    """Soft-delete a repository: hide it, stop scheduled sync, keep history."""
    now = datetime.now(timezone.utc)
    repo.is_archived = True
    repo.archived_at = now
    repo.deleted_at = now
    repo.enabled = False
    repo.auto_sync_enabled = False
    db.flush()
    return repo


def restore_repository(db: Session, repo: GithubRepository) -> GithubRepository:
    """Bring an archived repository back; the sync policy stays off on purpose."""
    repo.is_archived = False
    repo.archived_at = None
    repo.deleted_at = None
    repo.enabled = True
    db.flush()
    return repo


def repository_usage(db: Session, repo: GithubRepository) -> dict[str, int]:
    """Child rows that a hard delete would either orphan or be blocked by."""
    history_count = db.scalar(
        select(func.count()).select_from(SyncHistory).where(SyncHistory.repository_id == repo.id)
    )
    file_count = db.scalar(
        select(func.count()).select_from(SourceFile).where(SourceFile.repository_id == repo.id)
    )
    return {"sync_history": int(history_count or 0), "source_files": int(file_count or 0)}


def delete_repository(db: Session, repo: GithubRepository) -> dict[str, int]:
    """Delete a repository together with the rows that exist only for it.

    The question bank is global (``questions``/``exam_papers`` keep their own
    rows), so removing a repository never loses imported questions or answer
    history. What goes away is the sync bookkeeping — ``sync_changes``,
    ``sync_history`` — and the per-repository ``source_files`` links. Forked
    repositories stay independent: their lineage falls back to the plain
    ``upstream_full_name`` string, so ``parent_repository_id`` is cleared
    instead of cascading.
    """
    usage = repository_usage(db, repo)
    history_ids = list(
        db.scalars(select(SyncHistory.id).where(SyncHistory.repository_id == repo.id))
    )
    if history_ids:
        db.execute(delete(SyncChange).where(SyncChange.history_id.in_(history_ids)))
        db.execute(delete(SyncHistory).where(SyncHistory.id.in_(history_ids)))
    db.execute(delete(SourceFile).where(SourceFile.repository_id == repo.id))
    db.execute(
        update(GithubRepository)
        .where(GithubRepository.parent_repository_id == repo.id)
        .values(parent_repository_id=None)
    )
    db.delete(repo)
    db.flush()
    return usage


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
            reason=(
                f"官方仓库的 {repo.branch} 分支受保护，未执行同步。"
                "若这是你自己的仓库，请把该仓库的 role 改为 fork（仓库管理 → 编辑，"
                f'或 PATCH /api/v1/admin/repos/{repo.id} {{"role": "fork"}}）后重试。'
            ),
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
    # Commit the "running" row *before* the slow git work starts. SQLite allows a
    # single writer: keeping the insert uncommitted would hold the write lock
    # across a clone/fetch and every other writer (worker, scheduler, another
    # admin request) would fail with "database is locked" once its busy timeout
    # expires. The row is updated to success/failed at the end of the run, so a
    # crash in between still leaves a visible "running" entry.
    db.commit()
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
        # Persist the failure instead of leaving the row at "running": the
        # running row was already committed above, so a rollback would hide the
        # error from the history list.
        db.commit()
        raise
