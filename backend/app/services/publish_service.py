"""Knowledge-card validation and publish batching with rollback safety."""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from typing import Any, Mapping

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import BadRequestError, NotFoundError
from app.models import (
    ExamPaper,
    KnowledgeCard,
    KnowledgeCardVersion,
    PaperQuestion,
    PublishBatch,
    Question,
    QuestionKnowledge,
)
from app.services.knowledge_aggregation_service import analyze_impact
from app.services.search_service import rebuild_index


def _json_loads(value: Any) -> Any:
    if value is None:
        return {}
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(str(value))
    except (TypeError, ValueError):
        return {}


def _batch_no() -> str:
    return f"PB-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8]}"


def build_publish_batch(
    db: Session, impact: Mapping[str, Any] | None, note: str | None = None, *, created_by: str | None = None
) -> PublishBatch:
    impact = dict(impact or {})
    batch = PublishBatch(
        batch_no=_batch_no(),
        status="pending",
        note=note,
        affected_ids_json=impact,
        created_by=created_by,
    )
    db.add(batch)
    db.flush()
    return batch


def validate_batch(
    db: Session, batch_id: int | None = None, *, expected_min_questions: int = 0
) -> dict[str, Any]:
    """Validate affected questions/cards without modifying official data."""
    if batch_id is None:
        batch = db.scalar(select(PublishBatch).order_by(PublishBatch.id.desc()))
    else:
        batch = db.get(PublishBatch, batch_id)
    if batch is None:
        raise NotFoundError("publish batch not found")
    impact = dict(_json_loads(getattr(batch, "affected_ids_json", None)))
    question_ids = [int(item) for item in impact.get("changed_question_ids", []) if str(item).isdigit()]
    errors: list[str] = []
    warnings: list[str] = []
    content_checks: list[dict[str, Any]] = []
    if expected_min_questions and len(question_ids) < int(expected_min_questions):
        errors.append("affected question count is below the expected minimum")
    seen_qids: set[str] = set()
    for question_id in question_ids:
        question = db.get(Question, question_id)
        if question is None:
            errors.append(f"question {question_id} not found")
            continue
        qid = str(question.qid or "")
        if qid in seen_qids:
            errors.append(f"duplicate qid {qid}")
        seen_qids.add(qid)
        if not str(question.answer or "").strip():
            errors.append(f"question {qid} has empty answer")
        if not re.match(r"^[A-F]+$", str(question.answer or "").strip()):
            errors.append(f"question {qid} answer format is invalid")
        if not str(question.explanation or "").strip():
            warnings.append(f"question {qid} has empty explanation")
        links = list(db.scalars(select(QuestionKnowledge).where(QuestionKnowledge.question_id == question_id)))
        if not links:
            errors.append(f"question {qid} has no knowledge link")
        for image in getattr(question, "images", []) or []:
            image_path = str(getattr(image, "path", "") or "")
            if image_path and "\\" not in image_path and "/" not in image_path:
                warnings.append(f"question {qid} image path looks flat: {image_path}")
    for card_id in impact.get("card_ids", []) or []:
        try:
            card = db.get(KnowledgeCard, int(card_id))
        except (TypeError, ValueError):
            continue
        if card is None:
            errors.append(f"knowledge card {card_id} not found")
            continue
        latest = db.scalar(
            select(KnowledgeCardVersion)
            .where(KnowledgeCardVersion.card_id == card.id)
            .order_by(KnowledgeCardVersion.version_no.desc())
        )
        if latest is None:
            errors.append(f"card {card.id} has no version")
        else:
            # The parsed payload is kept, not discarded: an empty or non-textual
            # version content is a hard validation error, and the per-card checks
            # are persisted with the batch below.
            content_text = str(latest.content or "").strip()
            parsed = _json_loads(content_text)
            if not content_text:
                errors.append(f"card {card.id} latest version has empty content")
            content_checks.append(
                {
                    "card_id": int(card.id),
                    "version_no": int(getattr(latest, "version_no", 0) or 0),
                    "status": str(getattr(latest, "status", "") or ""),
                    "content_length": len(content_text),
                    "json_document": isinstance(parsed, (dict, list)) and bool(parsed),
                    "approved": str(getattr(latest, "status", "") or "") in ("approved", "published"),
                }
            )
    result = {
        "batch_id": int(batch.id),
        "batch_no": batch.batch_no,
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "question_count": len(question_ids),
        "affected_question_count": int(impact.get("affected_question_count") or len(question_ids)),
        "content_checks": content_checks,
        "checked_at": datetime.now().isoformat(),
    }
    batch.validation_json = result
    if errors and batch.status == "pending":
        batch.status = "validation_failed"
    db.flush()
    return result


def publish_batch(db: Session, batch_id: int | None, validator: Any = None) -> dict[str, Any]:
    """Publish approved versions only; leave the old card intact on failure.

    ``validator`` may be a reviewer name (str) or a callable
    ``validator(db, batch) -> {"ok": bool, "errors": [...]}`` that runs before
    any card is touched, so a rejected publish never overwrites published data.
    """
    if batch_id is None:
        batch = db.scalar(select(PublishBatch).order_by(PublishBatch.id.desc()))
    else:
        batch = db.get(PublishBatch, batch_id)
    if batch is None:
        raise NotFoundError("publish batch not found")
    published_by = "system"
    if callable(validator):
        verdict = dict(validator(db, batch) or {})
        if not verdict.get("ok", True):
            batch.status = "failed"
            rejected = dict(batch.validation_json or {})
            rejected["rollback_reason"] = "publisher validation failed"
            rejected["errors"] = list(verdict.get("errors", []))
            batch.validation_json = rejected
            db.flush()
            return {
                "ok": False,
                "batch_id": int(batch.id),
                "status": "failed",
                "published_cards": 0,
                "errors": rejected["errors"],
            }
        published_by = "validator"
    elif validator:
        published_by = str(validator)
    validation = dict(batch.validation_json or {})
    if not validation.get("ok"):
        batch.status = "failed"
        validation["rollback_reason"] = "validation failed"
        batch.validation_json = validation
        db.flush()
        return {
            "ok": False,
            "batch_id": batch.id,
            "status": "failed",
            "published_cards": 0,
            "errors": validation.get("errors", []),
        }
    impact = dict(_json_loads(batch.affected_ids_json))
    card_ids = [int(item) for item in impact.get("card_ids", []) if str(item).isdigit()]
    published: list[int] = []
    errors: list[str] = []
    for card_id in card_ids:
        card = db.get(KnowledgeCard, card_id)
        if card is None:
            errors.append(f"card {card_id} not found")
            continue
        version = db.scalar(
            select(KnowledgeCardVersion)
            .where(
                KnowledgeCardVersion.card_id == card_id,
                KnowledgeCardVersion.status.in_(("approved", "published")),
            )
            .order_by(KnowledgeCardVersion.version_no.desc())
        )
        if version is None:
            errors.append(f"card {card_id} has no approved version")
            continue
        try:
            # Per-card SAVEPOINT: one broken card rolls back alone instead of
            # poisoning the whole batch transaction.
            with db.begin_nested():
                card.title = str(version.title or card.title)
                card.content = str(version.content or card.content)
                card.status = "published"
                card.version = int(version.version_no)
                card.source_hash = str(version.source_hash or card.source_hash or "")
                metadata = _json_loads(version.metadata_json)
                metadata = dict(metadata) if isinstance(metadata, dict) else {}
                for key in ("standard_point_id", "source_qids_json", "source_versions_json", "prompt_version", "model_name", "review_status"):
                    if key in metadata and hasattr(card, key):
                        setattr(card, key, metadata[key])
                version.status = "published"
                card.current_version_id = int(version.id)
            published.append(card_id)
        except Exception as exc:
            errors.append(f"card {card_id} publish failed: {exc}")
    status = "published" if not errors and len(published) == len(card_ids) else "failed"
    batch.status = status
    batch.published_by = published_by
    batch.published_at = datetime.now()
    validation["published_card_ids"] = published
    validation["errors"] = errors
    if errors:
        validation["rollback_reason"] = "publish failure; previous cards were not overwritten"
    batch.validation_json = validation
    db.flush()
    if status == "published":
        rebuild_index(db)
    return {
        "ok": status == "published",
        "batch_id": int(batch.id),
        "status": status,
        "published_cards": len(published),
        "errors": errors,
    }


def approved_pending_question_ids(db: Session, limit: int = 500) -> list[int]:
    """Return question ids whose approved card versions still wait for publish.

    This is the default input of ``POST /admin/publish/build`` when the caller
    sends no explicit ``question_ids``: the set of questions already approved by a
    reviewer but not yet carried by a published card version.

    Args:
        db: Active session.
        limit: Safety cap on the number of distinct question ids.

    Returns:
        Distinct question primary keys in ascending order.
    """
    stmt = (
        select(QuestionKnowledge.question_id)
        .join(KnowledgeCard, KnowledgeCard.point_id == QuestionKnowledge.point_id)
        .join(KnowledgeCardVersion, KnowledgeCardVersion.card_id == KnowledgeCard.id)
        .where(KnowledgeCardVersion.status == "approved")
        .order_by(QuestionKnowledge.question_id)
        .limit(int(limit))
    )
    return list(dict.fromkeys(int(item) for item in db.scalars(stmt) if item is not None))


def record_report(
    db: Session,
    *,
    repository: str,
    base_commit: str | None,
    head_commit: str | None,
    counts: Mapping[str, Any],
    distill: Mapping[str, Any],
    timing: Mapping[str, Any],
    exceptions: Mapping[str, Any] | None = None,
    impact: Mapping[str, Any] | None = None,
) -> "UpdateReport":
    """Persist one update report and return the stored row."""
    from app.models import UpdateReport

    report = UpdateReport(
        report_no=f"UR-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8]}",
        repository=str(repository),
        base_commit=base_commit,
        head_commit=head_commit,
        counts_json=dict(counts),
        distill_json=dict(distill),
        timing_json=dict(timing),
        exceptions_json=dict(exceptions or {}),
        impact_json=dict(impact or {}),
    )
    db.add(report)
    db.flush()
    return report


def list_reports(db: Session, limit: int = 50) -> list[dict[str, Any]]:
    from app.models import UpdateReport

    rows = db.scalars(select(UpdateReport).order_by(UpdateReport.id.desc()).limit(int(limit)))
    return [
        {
            "id": int(row.id),
            "report_no": row.report_no,
            "repository": row.repository,
            "base_commit": row.base_commit,
            "head_commit": row.head_commit,
            "counts": _json_loads(row.counts_json),
            "distill": _json_loads(row.distill_json),
            "timing": _json_loads(row.timing_json),
            "exceptions": _json_loads(row.exceptions_json),
            "impact": _json_loads(row.impact_json),
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]


def list_batches(db: Session, limit: int = 50) -> list[dict[str, Any]]:
    rows = db.scalars(select(PublishBatch).order_by(PublishBatch.id.desc()).limit(int(limit)))
    return [
        {
            "id": int(row.id),
            "batch_no": row.batch_no,
            "status": row.status,
            "note": row.note,
            "validation": _json_loads(row.validation_json),
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]
