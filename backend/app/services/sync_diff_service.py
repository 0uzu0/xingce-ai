"""Repository commit/file/qid diffing and safe incremental application.

The sync path never reverts user-history tables. Official branch repositories
are blocked from automatic overwrite; changed questions are archived rather
than deleted, and only questions whose substantive hash changed are enqueued
for distillation.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import ConflictError
from app.models import (
    GithubRepository,
    Question,
    QuestionVersion,
    SyncChange,
    SyncHistory,
)
from app.services.github_service import MAIN_BRANCHES, SyncError, _run_git, refresh_from_remote, staging_dir_for
from app.services.importer import import_corpus
from app.services.parser import parse_paper

MARKDOWN_SUFFIXES = {".md"}


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _git_text(*args: str, cwd: Path) -> list[str]:
    try:
        return [line for line in _run_git(*args, cwd=cwd).splitlines() if line.strip()]
    except SyncError:
        return []


def snapshot_path(root: Path | str) -> dict[str, Any]:
    """Hash every Markdown file and extract its qids without importing it."""
    path = Path(root)
    if not path.is_dir():
        raise FileNotFoundError(f"Question source directory does not exist: {path}")
    files: dict[str, str] = {}
    questions: dict[str, dict[str, Any]] = {}
    papers = [parse_paper(item, path) for item in sorted(path.rglob("*.md")) if item.is_file()]
    for paper in papers:
        files[paper.relative_path] = paper.file_sha256
        for parsed in paper.questions:
            qid = str(parsed.qid or "").strip()
            if not qid:
                continue
            data = parsed.to_dict()
            data["qid"] = qid
            data["path"] = paper.relative_path
            data["file_sha"] = paper.file_sha256
            questions[qid] = data
    return {"root": str(path), "files": files, "questions": questions}


def diff_snapshots(base: Mapping[str, Any], head: Mapping[str, Any]) -> dict[str, Any]:
    """Classify file and qid changes between two snapshots."""
    base_files = dict(base.get("files") or {})
    head_files = dict(head.get("files") or {})
    base_questions = dict(base.get("questions") or {})
    head_questions = dict(head.get("questions") or {})
    file_changes: list[dict[str, str]] = []
    for file_path in sorted(set(base_files) | set(head_files)):
        old = base_files.get(file_path)
        new = head_files.get(file_path)
        if old is None:
            file_changes.append({"path": file_path, "change_type": "added"})
        elif new is None:
            file_changes.append({"path": file_path, "change_type": "deleted"})
        elif old != new:
            file_changes.append({"path": file_path, "change_type": "modified"})

    questions: list[dict[str, Any]] = []
    counts = {
        "added": 0,
        "modified": 0,
        "answer_changed": 0,
        "explanation_changed": 0,
        "image_changed": 0,
        "dir_moved": 0,
        "deleted": 0,
        "unchanged": 0,
    }
    for qid in sorted(set(base_questions) | set(head_questions)):
        old = base_questions.get(qid)
        new = head_questions.get(qid)
        fields: list[str] = []
        if old is None and new is not None:
            change_type = "added"
        elif new is None and old is not None:
            change_type = "deleted"
        else:
            assert old is not None and new is not None
            change_type = "unchanged"
            for field in (
                "stem",
                "options",
                "answer",
                "explanation",
                "material",
                "images",
                "normalized_hash",
                "substantive_hash",
            ):
                if old.get(field) != new.get(field):
                    fields.append(field)
            if old.get("path") != new.get("path"):
                fields.append("path")
            if fields:
                if any(field in fields for field in ("stem", "options", "material", "normalized_hash")):
                    change_type = "modified"
                elif "answer" in fields:
                    change_type = "answer_changed"
                elif "explanation" in fields:
                    change_type = "explanation_changed"
                elif "path" in fields:
                    # A pure directory move also shifts substantive_hash because
                    # the parser folds the source path into it.
                    change_type = "dir_moved"
                elif "images" in fields:
                    change_type = "image_changed"
                elif "substantive_hash" in fields:
                    change_type = "modified"
        counts[change_type] = counts.get(change_type, 0) + 1
        questions.append(
            {
                "qid": qid,
                "change_type": change_type,
                "fields": fields,
                "from_path": old.get("path") if old else None,
                "to_path": new.get("path") if new else None,
            }
        )
    return {
        "files": file_changes,
        "questions": questions,
        "counts": counts,
        "base": {"root": base.get("root")},
        "head": {"root": head.get("root")},
    }


def _checkout_commit(root: Path, commit: str | None) -> str | None:
    if not commit:
        return None
    _run_git("checkout", "--detach", "--force", commit, cwd=root)
    return _run_git("rev-parse", "HEAD", cwd=root)


def diff_repository(
    db: Session,
    repo: GithubRepository,
    base_commit: str | None = None,
    head_commit: str | None = None,
    local_path: Path | str | None = None,
) -> dict[str, Any]:
    """Compare two commits of the same repository with no database writes."""
    if repo.branch in MAIN_BRANCHES and repo.role.lower() == "official":
        raise ConflictError("official branch repositories cannot be diffed for automatic overwrite")
    root = Path(local_path) if local_path else staging_dir_for(repo)
    if not (root / ".git").is_dir():
        if local_path is None:
            refresh_from_remote(repo, staging_dir_for(repo))
        else:
            raise SyncError(f"local path is not a git repository: {root}")
    final_head = head_commit or repo.last_sync_commit or _run_git("rev-parse", "HEAD", cwd=root)
    final_base = base_commit or _run_git("rev-parse", f"{final_head}~1", cwd=root)
    try:
        _checkout_commit(root, final_base)
        base_snapshot = snapshot_path(root)
        _checkout_commit(root, final_head)
        head_snapshot = snapshot_path(root)
    finally:
        # Leave the staging tree on the HEAD commit: apply_diff imports the corpus
        # from this working tree, so restoring an older commit would silently
        # import stale content.
        _checkout_commit(root, final_head)
    result = diff_snapshots(base_snapshot, head_snapshot)
    result.update(
        {
            "repository": repo.full_name,
            "base_commit": final_base,
            "head_commit": final_head,
            # apply_diff needs the HEAD snapshot (root + parsed questions) to
            # import new content and to write versions; without it the apply leg
            # refuses to touch official rows.
            "head_snapshot": head_snapshot,
        }
    )
    return result


def apply_diff(
    db: Session,
    diff: Mapping[str, Any],
    *,
    enqueue: bool = True,
    archive_missing: bool = True,
) -> dict[str, Any]:
    """Apply a qid diff by creating new versions and archiving deletions.

    Old versions and all user-history rows remain intact. Only substantive
    qid changes produce new DistillTask rows; exact formatting-only file changes
    are not re-distilled.
    """
    from datetime import datetime

    from app.services.distill_service import enqueue

    from app.services.knowledge_aggregation_service import analyze_impact

    head_snapshot = dict(diff.get("head_snapshot") or {})
    head_questions = dict(head_snapshot.get("questions") or {})
    root = Path(str(head_snapshot.get("root") or ""))
    changed_ids: list[int] = []
    stats = {"added": 0, "modified": 0, "deleted": 0, "unchanged": 0, "enqueued": 0}
    actionable = [
        item
        for item in (diff.get("questions") or [])
        if str(item.get("change_type") or "")
        in {"added", "modified", "answer_changed", "explanation_changed", "image_changed", "dir_moved"}
        and str(item.get("qid") or "")
    ]
    if actionable and not root.is_dir():
        # Without a readable HEAD snapshot we refuse to touch existing rows so
        # the previous official data stays intact.
        raise FileNotFoundError(f"HEAD snapshot directory is missing: {root}")
    imported = False
    if actionable:
        # Import the whole HEAD corpus once; the importer is idempotent per
        # substantive hash and only writes versions for genuinely new content.
        import_corpus(root, db=db)
        imported = True
    for item in diff.get("questions") or []:
        qid = str(item.get("qid") or "")
        change = str(item.get("change_type") or "")
        if not qid:
            continue
        row = db.scalar(select(Question).where(Question.qid == qid).order_by(Question.id))
        if change == "deleted":
            if row is not None and archive_missing:
                row.is_archived = True
            stats["deleted"] += 1
            continue
        if change not in {"added", "modified", "answer_changed", "explanation_changed", "image_changed", "dir_moved"}:
            stats["unchanged"] += 1
            continue
        if not imported:
            import_corpus(root, db=db)
            imported = True
        db.flush()
        row = db.scalar(select(Question).where(Question.qid == qid).order_by(Question.id))
        if row is None:
            continue
        head = head_questions.get(qid, {})
        source_path = str(head.get("path") or item.get("to_path") or "")
        head_hash = str(head.get("substantive_hash") or "")
        latest = db.scalar(
            select(QuestionVersion)
            .where(QuestionVersion.question_id == row.id)
            .order_by(QuestionVersion.version_no.desc())
        )
        if latest is None or (head_hash and latest.substantive_hash != head_hash):
            # The importer could not create the HEAD version (for example the
            # qid already existed with identical content); record it explicitly
            # so the old version is preserved and the change is auditable.
            content = dict(head)
            latest = QuestionVersion(
                question_id=row.id,
                qid=qid,
                version_no=(latest.version_no + 1) if latest is not None else 1,
                content_json=content,
                answer_snapshot={"answer": content.get("answer")},
                explanation_snapshot=content.get("explanation"),
                normalized_hash=str(content.get("normalized_hash") or "") or None,
                substantive_hash=head_hash or None,
            )
            db.add(latest)
            db.flush()
        changed_ids.append(int(row.id))
        row.source_file_path = source_path or None
        if head_hash:
            row.substantive_hash = head_hash
        stats["added" if change == "added" else "modified"] += 1
        if enqueue and change != "dir_moved":
            enqueue(db, int(row.id), question_version_id=latest.id)
            stats["enqueued"] += 1
    db.flush()
    impact = analyze_impact(db, changed_ids)
    return {"stats": stats, "changed_question_ids": changed_ids, "impact": impact}


def record_sync_history(
    db: Session,
    repo: GithubRepository,
    diff: Mapping[str, Any],
    report: Mapping[str, Any],
) -> SyncHistory:
    history = SyncHistory(
        repository_id=repo.id,
        commit_sha=str(diff.get("head_commit") or repo.last_sync_commit or "") or None,
        status="success",
        started_at=__import__("datetime").datetime.now(),
        finished_at=__import__("datetime").datetime.now(),
        summary_json={
            "diff": dict(diff),
            "apply": dict(report),
            # SyncHistory has no base_commit column, so the base/head pair travels
            # in summary_json, the schema's JSON fallback for sync metadata.
            "base_commit": str(diff.get("base_commit") or "") or None,
            "head_commit": str(diff.get("head_commit") or "") or None,
        },
    )
    db.add(history)
    db.flush()
    for change in diff.get("files") or []:
        db.add(
            SyncChange(
                history_id=history.id,
                path=str(change.get("path") or ""),
                change_type=str(change.get("change_type") or "modified"),
                qid=None,
                details_json=change,
            )
        )
    for change in diff.get("questions") or []:
        db.add(
            SyncChange(
                history_id=history.id,
                path=str(change.get("to_path") or change.get("from_path") or ""),
                change_type=str(change.get("change_type") or "modified"),
                qid=str(change.get("qid") or "") or None,
                details_json=change,
            )
        )
    return history

def ensure_commit(root: Path, commit: str) -> None:
    """Make ``commit`` locally resolvable.

    Staging clones are shallow (``--depth 1``), so the commit a scheduled sync
    starts from may not exist locally yet; fetch just that commit (or unshallow
    as a last resort) before diffing.
    """
    if not commit:
        return
    try:
        _run_git("cat-file", "-e", f"{commit}^{{commit}}", cwd=root)
        return
    except SyncError:
        pass
    try:
        _run_git("fetch", "--depth", "1", "origin", commit, cwd=root)
    except SyncError:
        _run_git("fetch", "--unshallow", cwd=root)
    _run_git("cat-file", "-e", f"{commit}^{{commit}}", cwd=root)


def apply_repository_sync(
    db: Session,
    repo: GithubRepository,
    *,
    base_commit: str | None = None,
    head_commit: str | None = None,
    enqueue: bool = True,
    archive_missing: bool = True,
    refresh: bool = True,
) -> dict[str, Any]:
    """Incremental sync for one repository: fetch, diff, apply, record, advance.

    This is the path a *scheduled* sync takes: unlike a full staging import it
    compares the previously synced commit with the fetched HEAD, applies only
    the qid-level changes (new versions, archives, enqueued distillation) and
    finally advances ``repo.last_sync_commit`` so the next run does not repeat
    the same range.

    Args:
        db: Active session; the caller owns commit/rollback.
        repo: Repository row.
        base_commit: Range start; defaults to the previously synced commit.
        head_commit: Range end; defaults to the fetched remote HEAD.
        enqueue: Enqueue distillation for substantive changes.
        archive_missing: Archive questions deleted from the corpus.
        refresh: Fetch the remote first (False for a pre-staged tree).

    Returns:
        The apply report with ``base_commit``/``head_commit``, batch/history ids
        and the rendered update report.
    """
    from datetime import datetime

    from app.services import sync_report_service
    from app.services.publish_service import build_publish_batch

    root = staging_dir_for(repo)
    base = base_commit or repo.last_sync_commit
    head = head_commit
    if refresh:
        head = refresh_from_remote(repo, root) or head
    if not head:
        head = _run_git("rev-parse", "HEAD", cwd=root)
    if not base:
        base = _run_git("rev-parse", f"{head}~1", cwd=root)
    ensure_commit(root, base)

    diff = diff_repository(db, repo, base_commit=base, head_commit=head, local_path=root)
    report = apply_diff(db, diff, enqueue=enqueue, archive_missing=archive_missing)
    batch = build_publish_batch(db, report.get("impact"), note=f"sync diff {repo.full_name}")
    history = record_sync_history(db, repo, diff, report)
    resolved_head = str(diff.get("head_commit") or head)
    repo.last_sync_commit = resolved_head
    repo.last_sync_at = datetime.now()
    db.flush()

    report["sync_history_id"] = int(history.id)
    report["batch_id"] = int(batch.id)
    report["base_commit"] = diff.get("base_commit")
    report["head_commit"] = resolved_head
    report["report"] = sync_report_service.generate_report(
        db,
        {
            **report,
            "counts": dict(report.get("stats") or {}),
            "repository": repo.full_name,
            "branch": repo.branch,
            "base_commit": diff.get("base_commit"),
            "head_commit": resolved_head,
            "history_id": int(history.id),
            "consistency": report.get("consistency") or diff.get("consistency"),
            "exceptions": report.get("exceptions"),
            "timing": {"enqueue": enqueue, "archive_missing": archive_missing},
        },
        repo=repo,
    )
    return report
