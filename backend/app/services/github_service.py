"""GitHub sync service: staging import only, never overwrites official data."""
from __future__ import annotations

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


@dataclass
class SyncReport:
    repository: str
    branch: str
    commit: str | None
    changes: list[dict[str, Any]]
    protected: bool = True
    official_overwritten: bool = False
    blocked: bool = False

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
) -> SyncReport:
    """GitHub content is staged into a separate directory; official data is protected.

    Default branches of repositories marked `official` are refused outright.
    Staged imports are additive: existing official questions/papers are never
    deleted or overwritten by this service.
    """
    if repo.branch in MAIN_BRANCHES and repo.role.lower() == "official":
        report = SyncReport(
            repository=repo.full_name,
            branch=repo.branch,
            commit=repo.last_sync_commit,
            changes=[],
            protected=True,
            blocked=True,
        )
        history = SyncHistory(
            repository_id=repo.id,
            status="blocked",
            started_at=datetime.now(),
            finished_at=datetime.now(),
            summary_json=report.as_dict(),
        )
        db.add(history)
        log_event("WARN", "github_sync_blocked", db, repository=repo.full_name, branch=repo.branch)
        return report

    source = Path(local_path or settings.github_staging_path)
    source.mkdir(parents=True, exist_ok=True)
    history = SyncHistory(repository_id=repo.id, status="running", started_at=datetime.now())
    db.add(history)
    db.flush()
    changes: list[dict[str, Any]] = []
    try:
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
        report = SyncReport(
            repository=repo.full_name,
            branch=repo.branch,
            commit=repo.last_sync_commit,
            changes=changes,
            protected=True,
            official_overwritten=False,
        )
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
