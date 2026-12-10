"""Serialization helpers for ORM objects returned by the API layer."""
from __future__ import annotations
from typing import Any, Iterable

from app.models import Favorite, WrongQuestion


def question_payload(question: Any) -> dict[str, Any]:
    return {
        "id": question.id,
        "qid": question.qid,
        "question_type": question.question_type,
        "subject": question.subject,
        "module": question.module,
        "second_level": question.second_level,
        "difficulty": question.difficulty,
        "stem": question.stem,
        "options": question.options_json or {},
        "answer": question.answer,
        "explanation": question.explanation,
        "source": question.source,
        "status": question.status,
    }


def as_dict(row: Any) -> dict[str, Any]:
    if hasattr(row, "__table__"):
        return {
            column.name: getattr(row, column.name)
            for column in row.__table__.columns
        }
    return dict(row)


def session_payload(db: Any, session: Any) -> dict[str, Any]:
    from sqlalchemy import select
    from app.models import ExamSessionQuestion

    items = list(
        db.scalars(
            select(ExamSessionQuestion)
            .where(ExamSessionQuestion.session_id == session.id)
            .order_by(ExamSessionQuestion.seq)
        )
    )
    score = session.score_json or {}
    return {
        "id": session.id,
        "session_id": session.id,
        "user_id": session.user_id,
        "paper_id": session.paper_id,
        "status": session.status,
        "mode": session.mode,
        "started_at": session.started_at,
        "finished_at": session.finished_at,
        "score_json": session.score_json,
        "score": score.get("accuracy"),
        "total_questions": len(items),
        "answered_count": len([q for q in items if q.answer is not None]),
        "correct_count": len([q for q in items if q.is_correct]),
        "questions": [
            {
                "id": item.id,
                "question_id": item.question_id,
                "qid": None,
                "seq": item.seq,
                "answer": item.answer,
                "is_correct": item.is_correct,
                "answer_snapshot": item.answer_snapshot,
            }
            for item in items
        ],
    }


def wrong_payload(row: WrongQuestion) -> dict[str, Any]:
    payload = as_dict(row)
    question = getattr(row, "question", None)
    payload["stem"] = question.stem if question else None
    return payload


def wrong_payloads(rows: Iterable[WrongQuestion]) -> list[dict[str, Any]]:
    return [wrong_payload(row) for row in rows]


def favorite_payload(row: Favorite) -> dict[str, Any]:
    payload = as_dict(row)
    question = getattr(row, "question", None)
    payload["stem"] = question.stem if question else None
    return payload


def favorite_payloads(rows: Iterable[Favorite]) -> list[dict[str, Any]]:
    return [favorite_payload(row) for row in rows]


def point_payload(row: Any) -> dict[str, Any]:
    return as_dict(row)


def card_payload(row: Any) -> dict[str, Any]:
    return as_dict(row)


def relation_payload(row: Any) -> dict[str, Any]:
    return as_dict(row)
