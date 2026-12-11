"""Grading, answer validation and immutable exam report helpers."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AnswerEvent,
    ExamReport,
    ExamSession,
    ExamSessionQuestion,
    Question,
    UserAnswer,
)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def normalize_answer(answer: Any) -> str:
    """Normalize an answer to a stable string form for storage and grading."""
    from app.services.practice_service import _normalize

    if isinstance(answer, (list, tuple, set)):
        return "".join(sorted(_normalize(item) for item in answer))
    return _normalize(answer)


def validate_answer_format(answer: Any, question: Question | None) -> str:
    """Normalize and accept any non-empty answer.

    Invalid option letters are graded incorrect rather than rejected: the corpus
    contains legacy answers that do not follow the current A-D convention, and a
    wrong answer is still valid practice history.
    """
    normalized = normalize_answer(answer)
    if not normalized:
        from app.errors import BadRequestError

        raise BadRequestError("answer is required")
    return normalized


def grade_item(answer: str | None, gold: str | None) -> bool | None:
    """Return None when no official answer is configured, else a bool."""
    normalized_gold = normalize_answer(gold) if gold else ""
    if not normalized_gold:
        return None
    return normalize_answer(answer) == normalized_gold


def session_question(
    db: Session,
    session_id: int,
    question_id: int,
) -> ExamSessionQuestion:
    from app.errors import BadRequestError

    item = db.scalar(
        select(ExamSessionQuestion).where(
            ExamSessionQuestion.session_id == session_id,
            ExamSessionQuestion.question_id == question_id,
        )
    )
    if item is None:
        raise BadRequestError("question does not belong to this session")
    return item


def active_session(db: Session, session_id: int, user_id: int) -> ExamSession:
    from app.errors import BadRequestError, NotFoundError

    session = db.get(ExamSession, session_id)
    if session is None or session.user_id != user_id:
        raise NotFoundError("session not found")
    if session.status == "submitted" or (session.finished_at is not None):
        raise BadRequestError("session is already submitted")
    return session


def record_answer_event(
    db: Session,
    *,
    user_id: int,
    session: ExamSession,
    item: ExamSessionQuestion,
    answer: str,
    is_correct: bool | None,
    event_type: str = "answered",
    time_spent_seconds: int | None = None,
    metadata: dict[str, Any] | None = None,
) -> AnswerEvent:
    question = db.get(Question, item.question_id)
    snapshot = dict(item.answer_snapshot or {})
    event = AnswerEvent(
        user_id=user_id,
        session_id=session.id,
        session_question_id=item.id,
        question_id=item.question_id,
        question_version_id=item.question_version_id,
        qid=question.qid if question else None,
        source_id=getattr(question, "source_id", "default") or "default",
        source_qid=getattr(question, "source_qid", None),
        event_type=event_type,
        answer=answer,
        answer_snapshot={
            **snapshot,
            "answer": answer,
            "is_correct": is_correct,
            "time_spent_seconds": time_spent_seconds,
        },
        is_correct=is_correct,
        time_spent_seconds=time_spent_seconds,
        metadata_json=metadata,
    )
    db.add(event)
    db.flush()
    return event


def _answers_payload(report: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "question_id": item.get("question_id"),
            "qid": item.get("qid"),
            "seq": item.get("seq"),
            "answer": item.get("answer"),
            "is_correct": item.get("is_correct"),
            "answer_snapshot": item.get("answer_snapshot"),
        }
        for item in report.get("items", [])
    ]


def _question_versions_payload(report: dict[str, Any]) -> list[dict[str, Any]]:
    result = []
    for item in report.get("items", []):
        snapshot = dict(item.get("answer_snapshot") or {})
        result.append(
            {
                "question_id": item.get("question_id"),
                "qid": item.get("qid"),
                "question_version_id": snapshot.get("question_version_id"),
                "version_no": snapshot.get("version_no"),
                "content_json": snapshot.get("content_json") or snapshot.get("content"),
                "answer": item.get("correct_answer"),
                "explanation": item.get("explanation"),
            }
        )
    return result


def persist_report(db: Session, user_id: int, report: dict[str, Any]) -> None:
    """Persist an append-only ExamReport row for a submitted session."""
    session_id = report.get("session_id")
    existing = db.scalar(select(ExamReport).where(ExamReport.session_id == session_id))
    if existing is not None:
        return
    summary = {
        key: report.get(key)
        for key in (
            "total",
            "answered",
            "correct",
            "accuracy",
            "has_score_rule",
            "score",
            "score_json",
        )
        if key in report
    }
    metadata_json = {
        "mode": report.get("mode"),
        "paper_id": report.get("paper_id"),
        "finish_token": report.get("finish_token"),
        "finish_reason": report.get("finish_reason"),
        "auto_submitted": bool(report.get("auto_submitted", False)),
    }
    row = ExamReport(
        user_id=user_id,
        session_id=session_id,
        status="completed",
        score=report.get("score"),
        correct_count=report.get("correct", 0),
        total_count=report.get("total", 0),
        duration_seconds=report.get("duration_seconds"),
        summary_json=summary,
        answers_json=_answers_payload(report),
        question_versions_json=_question_versions_payload(report),
        snapshot_hash=report.get("snapshot_hash"),
        metadata_json=metadata_json,
        generated_at=_now(),
    )
    db.add(row)
    db.flush()


def stored_report(db: Session, session_id: int) -> dict[str, Any] | None:
    """Return the immutable stored report for a submitted session, if any."""
    row = db.scalar(select(ExamReport).where(ExamReport.session_id == session_id))
    if row is None:
        return None
    summary = dict(row.summary_json or {})
    metadata = dict(row.metadata_json or {})
    return {
        "session_id": session_id,
        "paper_id": metadata.get("paper_id"),
        "id": metadata.get("report_id", row.id),
        "total": row.total_count,
        "answered": summary.get("answered", row.total_count),
        "correct": row.correct_count,
        "accuracy": summary.get("accuracy", 0.0),
        "has_score_rule": bool(summary.get("has_score_rule", False)),
        "score": row.score,
        "score_json": summary.get("score_json") or {},
        "mode": metadata.get("mode"),
        "duration_seconds": row.duration_seconds,
        "items": row.answers_json or [],
        "generated_at": row.generated_at.isoformat() if row.generated_at else None,
        "finish_token": metadata.get("finish_token"),
        "finish_reason": metadata.get("finish_reason", "manual"),
        "auto_submitted": bool(metadata.get("auto_submitted", False)),
    }
