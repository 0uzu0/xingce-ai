"""Local-only AI tutor facts and distillation queue facade.

No external model is called unless a base URL and an API key are configured
(environment variables, or the key stored from the admin web UI). Local explanations always come from the DB.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services import ai_credentials
from app.models import DistillTask, KnowledgeCard, Question, QuestionVersion
from app.schemas import TutorRequest


def _request_value(request: Any, data: dict[str, Any], *names: str) -> Any:
    for name in names:
        value = data.get(name)
        if value is None:
            value = getattr(request, name, None)
        if value is not None:
            return value
    return None


def model_configured() -> bool:
    """True when a base URL and an API key are configured (env or web UI)."""
    return ai_credentials.is_enabled()


def resolve_question(
    db: Session, request: TutorRequest
) -> tuple[Question | None, QuestionVersion | None]:
    """Resolve a question from any supported request identifier."""
    question = None
    request_data = getattr(request, "__dict__", {})
    question_id = _request_value(request, request_data, "question_id", "qid_id", "questionId")
    if question_id is not None:
        question = db.get(Question, question_id)
    else:
        qid = _request_value(request, request_data, "qid", "question_qid")
        if qid:
            question = db.scalar(select(Question).where(Question.qid == qid))
    if question is None:
        text = str(_request_value(request, request_data, "question", "message", "prompt", "text") or "").strip()
        if text.startswith("#"):
            question = db.scalar(select(Question).where(Question.qid == text[1:]))
        if question is None and text:
            question = db.scalar(
                select(Question)
                .where(Question.stem.like(f"%{text[:80]}%"))
                .order_by(Question.id)
            )
    version = None
    version_id = _request_value(
        request, request_data, "question_version_id", "version_id", "version"
    )
    if version_id is not None:
        version = db.get(QuestionVersion, version_id)
    qid = _request_value(request, request_data, "qid", "question_qid")
    if version is None and question is not None and qid:
        version = db.scalar(
            select(QuestionVersion)
            .where(
                QuestionVersion.question_id == question.id,
                QuestionVersion.qid == qid,
            )
            .order_by(QuestionVersion.version_no.desc())
        )
    return question, version


def local_explanation(db: Session, question_id: int, version_id: int | None = None) -> dict[str, Any]:
    question = db.get(Question, question_id)
    if question is None:
        from app.errors import NotFoundError

        raise NotFoundError("question not found")
    explanation = question.explanation
    if version_id is not None:
        version = db.scalar(
            select(QuestionVersion).where(
                QuestionVersion.id == version_id,
                QuestionVersion.question_id == question_id,
            )
        )
        if version is not None:
            explanation = version.explanation_snapshot or explanation
    return {
        "qid": question.qid,
        "stem": question.stem,
        "answer": question.answer,
        "explanation": explanation or "",
        "source": question.source,
    }


def tutor_reply(db: Session, request: TutorRequest) -> dict[str, Any]:
    """Unified nine-section explanation used by /tutor/ask, /ai/explain, /ai/chat."""
    from app.services.tutor_service import nine_section_explanation

    return nine_section_explanation(db, request)


def enqueue_task(
    db: Session,
    question_id: int,
    priority: int = 0,
    prompt: str | None = None,
    question_version_id: int | None = None,
) -> dict[str, Any]:
    from app.services.distill_service import enqueue

    task = enqueue(db, question_id, priority, prompt, question_version_id)
    return {"id": task.id, "status": task.status, "question_id": task.question_id}


def list_tasks(db: Session, status: str | None = "pending", limit: int = 100) -> list[DistillTask]:
    from app.services.distill_service import list_tasks as _list

    return _list(db, status, limit)


def process_pending(db: Session) -> dict[str, Any]:
    pending = len(list_tasks(db, "pending"))
    enabled = model_configured()
    return {
        "pending": pending,
        "processed": 0,
        "model_configured": enabled,
        "reason": None if enabled else "no configured model; queue remains pending",
    }
