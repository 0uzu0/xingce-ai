"""Facade for repository sync and distillation queue operations."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app import serialization as serialize
from app.models import GithubRepository
from app.schemas import SyncRequest
from app.services import github_service


def _resolve_repository(db: Session, payload: SyncRequest) -> tuple[GithubRepository, bool]:
    """Resolve the target repository, registering it when it is new.

    Lookup order is ``repo_id`` → exact ``full_name``/``name`` match. An existing
    repository is returned untouched, which is what makes ``POST /admin/sync``
    idempotent: the second call performs an incremental re-sync instead of being
    rejected.

    Args:
        db: Active session; the caller owns commit/rollback.
        payload: Sync request.

    Returns:
        ``(repository, created)``.

    Raises:
        NotFoundError: when ``repo_id`` does not exist.
        BadRequestError: when no repository can be identified or registered.
    """
    from app.errors import BadRequestError, NotFoundError

    if payload.repo_id is not None:
        repo = db.get(GithubRepository, int(payload.repo_id))
        if repo is None:
            raise NotFoundError(f"repository {payload.repo_id} not found")
        return repo, False

    name = (payload.full_name or payload.name or "").strip()
    if name:
        for candidate in github_service.list_repositories(db):
            if candidate.full_name == name or candidate.name == name:
                return candidate, False

    register_name = name or (payload.url or "").strip()
    if not register_name:
        raise BadRequestError("name, full_name, url or repo_id is required")
    repo = github_service.register_repository(
        db,
        register_name,
        (payload.url or register_name),
        payload.branch,
        payload.role,
        parent_repository_id=payload.parent_repository_id,
        upstream_full_name=payload.upstream_full_name,
        auto_sync_enabled=payload.auto_sync_enabled,
        sync_interval_minutes=payload.sync_interval_minutes,
        source_dir=payload.source_dir,
    )
    return repo, True


def sync(db: Session, payload: SyncRequest) -> dict[str, Any]:
    """Register (new) or re-synchronise (existing) a staging-only repository.

    The commit range recorded for the sync comes from ``payload.base_commit`` /
    ``payload.head_commit``; ``base_commit`` defaults to the previously synced
    commit. A pinned ``head_commit`` is recorded on the history row without
    rewriting the staging working tree, so re-running a sync cannot corrupt it.

    Args:
        db: Active session; the caller owns commit/rollback.
        payload: Sync request from ``POST /admin/sync``.

    Returns:
        The serialized sync report plus repository metadata.
    """
    repo, created = _resolve_repository(db, payload)
    local_path = Path(payload.source_dir) if payload.source_dir else None
    base_commit = payload.base_commit or repo.last_sync_commit
    report = github_service.sync_repository(
        db,
        repo,
        local_path=local_path,
        dry_run=bool(payload.dry_run and not payload.apply),
        base_commit=base_commit,
        head_commit=payload.head_commit,
    )
    return {
        **report.as_dict(),
        "repository": serialize.as_dict(repo),
        "repository_name": repo.name,
        "repository_created": created,
        "branch": repo.branch,
        "base_commit": report.base_commit,
        "head_commit": report.head_commit,
    }


def sync_history(db: Session, limit: int = 50) -> list[dict[str, Any]]:
    """Return recent sync history rows in reverse chronological order."""
    rows = github_service.list_syncs(db)
    return [serialize.as_dict(row) for row in rows[:limit]]
