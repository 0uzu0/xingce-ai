"""Per-repository scheduled sync (定时同步) for GitHub data sources.

The container scheduler (``deploy/scheduler.py``) runs one corpus sync for the
whole deployment; this service is the in-process counterpart that the API can
configure per repository: each ``github_repositories`` row carries its own
``auto_sync_enabled`` / ``sync_interval_minutes`` policy and the runner only
touches repositories that are due.

Design notes:
    * ``run_due`` never raises for one repository's failure — a broken remote
      must not stop the other sources, and the failed attempt still records
      ``last_auto_sync_at`` so the runner does not hot-loop on it.
    * The runner is off unless ``XINGCE_AUTO_SYNC_ENABLED`` is true, so tests
      and read-only deployments never start background network work.
    * ``sync_facade.sync`` performs the real staging-only incremental import and
      keeps official content protected; this module only schedules it.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import GithubRepository
from app.schemas import SyncRequest
from app.services import github_service

LOGGER = logging.getLogger("xingce.autosync")

# A repository must not be polled more often than this, however small the
# configured interval is — protects GitHub and the staging working tree.
MIN_SYNC_INTERVAL_MINUTES = 5


def _now() -> datetime:
    """Naive UTC "now" — the same clock SQLite's CURRENT_TIMESTAMP uses.

    Rows created by ``server_default=func.now()`` store naive UTC, so mixing
    them with ``datetime.now()`` (local naive) would make a fresh repository
    look hours overdue in any non-UTC timezone.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _naive(value: datetime) -> datetime:
    """Drop tzinfo so naive (SQLite) and aware timestamps compare safely."""
    return value.replace(tzinfo=None) if value.tzinfo is not None else value


def sync_interval(repo: GithubRepository) -> timedelta:
    """Effective interval for one repository, clamped to the safe minimum."""
    minutes = int(getattr(repo, "sync_interval_minutes", 0) or 0)
    return timedelta(minutes=max(MIN_SYNC_INTERVAL_MINUTES, minutes))


def next_due_at(repo: GithubRepository, now: datetime | None = None) -> datetime | None:
    """When the repository is next due, or ``None`` when scheduling is off.

    The clock starts at the last automatic attempt (successful or not) and
    falls back to the registration time, so enabling scheduling on an old row
    syncs it on the next tick instead of waiting a full interval.
    """
    if not bool(getattr(repo, "auto_sync_enabled", False)):
        return None
    anchor = getattr(repo, "last_auto_sync_at", None) or getattr(repo, "created_at", None)
    if anchor is None:
        return _naive(now or _now())
    return _naive(anchor) + sync_interval(repo)


def is_due(repo: GithubRepository, now: datetime | None = None) -> bool:
    """True when scheduling is enabled and the next run time has passed."""
    moment = _naive(now or _now())
    due = next_due_at(repo, moment)
    return due is not None and due <= moment


def due_repositories(
    db: Session, now: datetime | None = None, limit: int | None = None
) -> list[GithubRepository]:
    """Enabled, non-archived repositories whose scheduled run has passed."""
    moment = now or _now()
    stmt = (
        select(GithubRepository)
        .where(
            GithubRepository.auto_sync_enabled.is_(True),
            GithubRepository.enabled.is_(True),
            GithubRepository.is_archived.is_(False),
        )
        .order_by(GithubRepository.id)
    )
    if limit is not None:
        stmt = stmt.limit(int(limit))
    return [repo for repo in db.scalars(stmt) if is_due(repo, moment)]


def _source_dir(repo: GithubRepository) -> str | None:
    config = repo.config_json if isinstance(repo.config_json, dict) else {}
    value = config.get("source_dir")
    return str(value) if value else None


def sync_repository_now(db: Session, repo: GithubRepository) -> dict[str, Any]:
    """Run one scheduled sync for ``repo`` and record the attempt time.

    Git sources take the incremental commit-diff path
    (``sync_diff_service.apply_repository_sync``): fetch, diff the previously
    synced commit against HEAD, apply qid-level changes, enqueue distillation
    for substantive changes and advance ``last_sync_commit``.

    A repository registered with an explicit ``source_dir`` has no commit range
    to compare, so it keeps the idempotent full-import path of
    ``sync_facade.sync`` (same as a manual re-sync).
    """
    from app.services.sync_facade import sync as facade_sync

    started = _now()
    source_dir = _source_dir(repo)
    try:
        if source_dir:
            payload = SyncRequest(
                repo_id=int(repo.id),
                name=repo.name,
                full_name=repo.full_name,
                url=repo.url,
                branch=repo.branch,
                role=repo.role,
                source_dir=source_dir,
            )
            report = facade_sync(db, payload)
            outcome = {
                "base_commit": report.get("base_commit"),
                "head_commit": report.get("head_commit"),
                "changes": len(report.get("changes") or []),
            }
        else:
            from app.services.sync_diff_service import apply_repository_sync

            report = apply_repository_sync(db, repo)
            stats = report.get("stats") or {}
            outcome = {
                "base_commit": report.get("base_commit"),
                "head_commit": report.get("head_commit"),
                "changes": sum(
                    int(stats.get(key) or 0) for key in ("added", "modified", "deleted")
                ),
                "enqueued": int(stats.get("enqueued") or 0),
            }
        repo.last_auto_sync_at = started
        db.flush()
        return {
            "repository_id": int(repo.id),
            "repository": repo.full_name,
            "status": "success",
            **outcome,
        }
    except Exception as exc:  # noqa: BLE001 - one bad source must not stop the rest
        # Record the attempt so the runner backs off for a full interval instead
        # of retrying a broken remote on every tick.
        repo.last_auto_sync_at = started
        db.flush()
        LOGGER.warning("scheduled sync failed repo=%s: %s", repo.full_name, exc)
        return {
            "repository_id": int(repo.id),
            "repository": repo.full_name,
            "status": "failed",
            "error": str(exc)[:500],
        }


def run_due(
    db: Session, now: datetime | None = None, limit: int | None = None
) -> dict[str, Any]:
    """Sync every due repository once; returns per-repository outcomes.

    Args:
        db: Active session; the caller owns commit/rollback.
        now: Clock override (tests use a fixed instant).
        limit: Maximum repositories to process in this round.

    Returns:
        ``{"checked", "synced", "failed", "results"}``.
    """
    moment = now or _now()
    repos = due_repositories(db, now=moment, limit=limit)
    results: list[dict[str, Any]] = []
    for repo in repos:
        results.append(sync_repository_now(db, repo))
    return {
        "checked": len(repos),
        "synced": sum(1 for item in results if item["status"] == "success"),
        "failed": sum(1 for item in results if item["status"] == "failed"),
        "results": results,
    }


def schedule_overview(db: Session, now: datetime | None = None) -> list[dict[str, Any]]:
    """Per-repository scheduling state for the admin UI."""
    moment = _naive(now or _now())
    rows: list[dict[str, Any]] = []
    for repo in db.scalars(select(GithubRepository).order_by(GithubRepository.id)):
        due = next_due_at(repo, moment)
        rows.append(
            {
                "repository_id": int(repo.id),
                "name": repo.name,
                "full_name": repo.full_name,
                "branch": repo.branch,
                "role": repo.role,
                "auto_sync_enabled": bool(getattr(repo, "auto_sync_enabled", False)),
                "sync_interval_minutes": int(
                    getattr(repo, "sync_interval_minutes", 0) or 0
                ),
                "last_auto_sync_at": (
                    repo.last_auto_sync_at.isoformat()
                    if getattr(repo, "last_auto_sync_at", None)
                    else None
                ),
                "next_due_at": due.isoformat() if due else None,
                "is_due": bool(due and due <= moment),
                "last_sync_commit": getattr(repo, "last_sync_commit", None),
            }
        )
    return rows


async def auto_sync_loop(
    stop_event: asyncio.Event,
    session_factory: Callable[[], Session],
    tick_seconds: int = 60,
) -> None:
    """Background loop: every tick, sync the repositories that are due.

    Blocking database/git work runs in a worker thread so the event loop keeps
    serving requests; the loop exits when ``stop_event`` is set.
    """
    interval = max(5, int(tick_seconds or 60))
    LOGGER.info("auto-sync loop started tick=%ss", interval)
    while not stop_event.is_set():
        try:
            await asyncio.to_thread(_tick, session_factory)
        except Exception:  # noqa: BLE001 - the loop must survive any tick failure
            LOGGER.exception("auto-sync tick failed")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue
    LOGGER.info("auto-sync loop stopped")


def _tick(session_factory: Callable[[], Session]) -> dict[str, Any]:
    """One loop iteration on its own session/transaction."""
    with session_factory() as db:
        try:
            result = run_due(db)
            db.commit()
        except Exception:
            db.rollback()
            raise
    if result["checked"]:
        LOGGER.info(
            "auto-sync tick checked=%s synced=%s failed=%s",
            result["checked"],
            result["synced"],
            result["failed"],
        )
    return result
