"""AI distillation queue: enqueue/review only; never auto-runs without a model."""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import DistillTask, Question, QuestionVersion


def enqueue(
    db: Session,
    question_id: int,
    priority: int = 0,
    prompt: str | None = None,
    question_version_id: int | None = None,
) -> DistillTask:
    question = db.get(Question, question_id)
    if question is None:
        from app.errors import NotFoundError

        raise NotFoundError("question not found")
    if question_version_id is None:
        version = db.scalar(
            select(QuestionVersion)
            .where(QuestionVersion.question_id == question_id)
            .order_by(QuestionVersion.version_no.desc())
        )
        question_version_id = version.id if version else None
    existing = db.scalar(
        select(DistillTask)
        .where(
            DistillTask.question_id == question_id,
            DistillTask.question_version_id == question_version_id,
            DistillTask.status.in_(("pending", "processing", "running", "review_required", "paused")),
        )
        .order_by(DistillTask.id.desc())
    )
    if existing is not None:
        # Re-enqueuing an unchanged question must not create duplicate work.
        return existing
    version = db.get(QuestionVersion, question_version_id) if question_version_id else None
    substantive_hash = getattr(version, "substantive_hash", None) or getattr(question, "substantive_hash", None)
    row = DistillTask(
        question_id=question_id,
        question_version_id=question_version_id,
        status="pending",
        priority=priority,
        task_type="distill",
        source_id=str(question.qid or f"question-{question_id}"),
        question_version_no=getattr(version, "version_no", None),
        input_json=json.dumps(
            {
                "qid": question.qid,
                "stem": question.stem,
                "answer": question.answer,
                "explanation": question.explanation,
                "substantive_hash": substantive_hash,
                "prompt": prompt or "基于官方解析生成知识点卡片；不得编造答案。",
            },
            ensure_ascii=False,
        ),
        review_status="pending",
        created_at=datetime.now(),
    )
    db.add(row)
    db.flush()
    return row


def list_tasks(db: Session, status: str | None = "pending", limit: int = 100) -> list[DistillTask]:
    stmt = select(DistillTask)
    if status:
        stmt = stmt.where(DistillTask.status == status)
    return list(db.scalars(stmt.order_by(DistillTask.priority.desc(), DistillTask.id).limit(limit)))


def review_task(db: Session, task_id: int, approved: bool, reviewer: str) -> DistillTask:
    from app.errors import NotFoundError

    row = db.get(DistillTask, task_id)
    if row is None:
        raise NotFoundError("distill task not found")
    row.review_status = "approved" if approved else "rejected"
    row.reviewed_by = reviewer
    row.reviewed_at = datetime.now()
    db.flush()
    return row


def process_pending(db: Session) -> dict[str, Any]:
    """No-op unless a real OpenAI-compatible model is explicitly configured."""
    from sqlalchemy import func

    backlog = db.scalar(
        select(func.count()).select_from(DistillTask).where(DistillTask.status == "pending")
    )
    enabled = settings.ai_enabled and bool(settings.ai_base_url) and bool(settings.ai_api_key)
    return {
        "pending": int(backlog or 0),
        "processed": 0,
        "model_configured": bool(enabled),
        "reason": None if enabled else "no configured model; queue left pending",
    }
