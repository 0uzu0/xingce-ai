"""Statistics computed directly from persisted user activity."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ExamSession, Question, StudyRecord, WrongQuestion


def _range(db: Session, user_id: int, days: int | None, activity: str | None):
    stmt = select(StudyRecord).where(StudyRecord.user_id == user_id)
    if activity:
        stmt = stmt.where(StudyRecord.activity == activity)
    if days:
        cutoff = datetime.now() - timedelta(days=days)
        stmt = stmt.where(StudyRecord.created_at >= cutoff)
    return list(db.scalars(stmt))


def user_stats(db: Session, user_id: int, days: int | None = None) -> dict[str, Any]:
    records = _range(db, user_id, days, None)
    answered = [r for r in records if r.activity.endswith("_answer")]
    correct = sum(1 for r in answered if r.is_correct)
    by_day = Counter(r.created_at.date().isoformat() if r.created_at else "unknown" for r in records)
    by_module: Counter[str] = Counter()
    if answered:
        qids = [r.question_id for r in answered]
        rows = db.scalars(select(Question).where(Question.id.in_(qids)))
        for question in rows:
            by_module[question.module or "unknown"] += 1
    wrong_open = int(
        db.scalar(
            select(func.count())
            .select_from(WrongQuestion)
            .where(WrongQuestion.user_id == user_id, WrongQuestion.resolved.is_(False))
        ) or 0
    )
    sessions = int(
        db.scalar(select(func.count()).select_from(ExamSession).where(ExamSession.user_id == user_id))
        or 0
    )
    total_minutes = round(sum(r.duration_seconds or 0 for r in records) / 60, 2)
    return {
        "user_id": user_id,
        "range_days": days,
        "activities": len(records),
        "answered": len(answered),
        "correct": correct,
        "accuracy": correct / len(answered) if answered else 0.0,
        "open_wrong_questions": wrong_open,
        "sessions": sessions,
        "study_minutes": total_minutes,
        "by_day": dict(sorted(by_day.items())),
        "by_module": dict(sorted(by_module.items())),
    }
