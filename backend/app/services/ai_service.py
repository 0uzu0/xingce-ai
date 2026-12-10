"""Local-only AI tutor facts and distillation queue facade.

No external model is called unless XINGCE_AI_BASE_URL and XINGCE_AI_API_KEY
are explicitly configured. Local explanations always come from the DB.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL
from app.models import DistillTask, KnowledgeCard, Question, QuestionVersion
from app.schemas import TutorRequest


def model_configured() -> bool:
    return bool(OPENAI_BASE_URL and OPENAI_API_KEY)


def _resolve_question(
    db: Session, request: TutorRequest
) -> tuple[Question | None, QuestionVersion | None]:
    """Resolve a question from any supported request identifier."""
    question = None
    if request.question_id is not None:
        question = db.get(Question, request.question_id)
    elif request.qid:
        question = db.scalar(select(Question).where(Question.qid == request.qid))
    if question is None:
        text = (request.question or request.message or "").strip()
        if text.startswith("#"):
            question = db.scalar(select(Question).where(Question.qid == text[1:]))
        if question is None and text:
            question = db.scalar(
                select(Question)
                .where(Question.stem.like(f"%{text[:80]}%"))
                .order_by(Question.id)
            )
    version = None
    if request.question_version_id is not None:
        version = db.get(QuestionVersion, request.question_version_id)
    if version is None and question is not None and request.qid:
        version = db.scalar(
            select(QuestionVersion)
            .where(
                QuestionVersion.question_id == question.id,
                QuestionVersion.qid == request.qid,
            )
            .order_by(QuestionVersion.version.desc())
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
    question, version = _resolve_question(db, request)
    if question is not None:
        explanation = (version.explanation_snapshot if version else None) or question.explanation or ""
        facts = {
            "qid": question.qid,
            "stem": question.stem,
            "answer": question.answer,
            "explanation": explanation,
            "source": question.source,
        }
    else:
        # Free-form question with no matching item: answer only from the local
        # knowledge cards; never call a model unless explicitly configured.
        cards = list(db.scalars(select(KnowledgeCard).limit(5)))
        explanation = "\n".join(
            f"{card.title}: {(card.content or '')[:300]}" for card in cards
        )
        facts = {
            "qid": None,
            "stem": request.question or request.message or "",
            "answer": None,
            "explanation": explanation,
            "source": "local_kb",
        }
    if not model_configured():
        citations = []
        if question is not None:
            citations.append(
                {
                    "type": "official_explanation",
                    "qid": facts["qid"],
                    "source": facts["source"] or "local corpus",
                }
            )
        else:
            citations.extend(
                {"type": "knowledge_card", "title": card.title, "source": f"knowledge_card:{card.id}"}
                for card in cards
            )
        return {
            "answer": explanation or "当前题库暂无官方解析或本地知识卡。",
            "source": "local_kb",
            "local": True,
            "citations": citations,
            "question_id": question.id if question else None,
            "question_version_id": version.id if version else None,
            "model_config_id": None,
        }
    if question is None:
        # A configured model still needs local grounding; without a resolvable
        # question there is nothing official to quote.
        return {
            "answer": explanation or "当前题库暂无官方解析或本地知识卡。",
            "source": "local_kb",
            "local": True,
            "citations": citations,
            "question_id": None,
            "question_version_id": None,
            "model_config_id": None,
        }
    request.question_id = question.id
    request.question_version_id = version.id if version else None
    from app.services.tutor_service import tutor_answer

    return tutor_answer(db, request)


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
