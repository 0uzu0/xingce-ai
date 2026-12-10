"""Wrong-question book, spaced-review queue and favorites."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Favorite, Question, WrongQuestion
from app.services.practice_service import _now


def record_wrong(
    db: Session,
    user_id: int,
    question_id: int,
    reason: str | None = None,
    resolved: bool = False,
) -> WrongQuestion:
    question = db.get(Question, question_id)
    if question is None:
        from app.errors import NotFoundError

        raise NotFoundError("question not found")
    row = db.scalar(
        select(WrongQuestion).where(
            WrongQuestion.user_id == user_id, WrongQuestion.question_id == question_id
        )
    )
    if row is None:
        row = WrongQuestion(
            user_id=user_id, question_id=question_id, qid=question.qid, wrong_count=0
        )
        db.add(row)
    row.wrong_count += 1
    row.last_wrong_at = _now()
    row.resolved = resolved
    if reason:
        row.reason = reason
    db.flush()
    return row


def list_wrong(db: Session, user_id: int, include_resolved: bool = False) -> list[WrongQuestion]:
    stmt = (
        select(WrongQuestion)
        .options(selectinload(WrongQuestion.question))
        .where(WrongQuestion.user_id == user_id)
    )
    if not include_resolved:
        stmt = stmt.where(WrongQuestion.resolved.is_(False))
    return list(
        db.scalars(stmt.order_by(WrongQuestion.last_wrong_at.desc(), WrongQuestion.id))
    )


def mark_reviewed(db: Session, user_id: int, wrong_id: int) -> WrongQuestion:
    from app.errors import NotFoundError

    row = db.scalar(
        select(WrongQuestion).where(WrongQuestion.id == wrong_id, WrongQuestion.user_id == user_id)
    )
    if row is None:
        raise NotFoundError("wrong question not found")
    row.last_reviewed_at = _now()
    db.flush()
    return row


def review_queue(db: Session, user_id: int, limit: int = 20) -> list[dict[str, Any]]:
    rows = list_wrong(db, user_id)
    now = _now()
    due: list[tuple[float, WrongQuestion]] = []
    for row in rows:
        days = min(2 ** max(0, row.wrong_count - 1), 30)
        due_at = (row.last_reviewed_at or row.last_wrong_at or now) + timedelta(days=days)
        if due_at <= now:
            due.append((due_at.timestamp(), row))
    due.sort(key=lambda pair: pair[0])
    return [
        {
            "id": row.id,
            "qid": row.qid,
            "question_id": row.question_id,
            "wrong_count": row.wrong_count,
            "due_at": datetime.fromtimestamp(ts).isoformat() + "Z",
            "reason": row.reason,
        }
        for ts, row in due[:limit]
    ]


def add_favorite(db: Session, user_id: int, question_id: int) -> Favorite:
    question = db.get(Question, question_id)
    if question is None:
        from app.errors import NotFoundError

        raise NotFoundError("question not found")
    row = db.scalar(
        select(Favorite).where(Favorite.user_id == user_id, Favorite.question_id == question_id)
    )
    if row is None:
        row = Favorite(user_id=user_id, question_id=question_id, qid=question.qid)
        db.add(row)
        db.flush()
    return row


def remove_favorite(db: Session, user_id: int, question_id: int) -> bool:
    row = db.scalar(
        select(Favorite).where(Favorite.user_id == user_id, Favorite.question_id == question_id)
    )
    if row is not None:
        db.delete(row)
        return True
    return False


def list_favorites(db: Session, user_id: int) -> list[Favorite]:
    return list(
        db.scalars(
            select(Favorite)
            .options(selectinload(Favorite.question))
            .where(Favorite.user_id == user_id)
            .order_by(Favorite.created_at.desc(), Favorite.id)
        )
    )
