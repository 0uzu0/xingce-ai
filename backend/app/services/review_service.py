"""Wrong-question book, review trails, mastery and favorites."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Favorite, Question, WrongQuestion, WrongQuestionReview
from app.services.practice_service import _now, _set_attr


def _history_model(db: Session) -> type[Any] | None:
    """Optional review-history model supplied by the parallel schema agent."""
    if hasattr(WrongQuestionReview, "__table__"):
        return WrongQuestionReview
    return getattr(db, "_wrong_review_model", None) or None


def _history_model_from_metadata(db: Session) -> type[Any] | None:
    """Find a wrong-review table introduced by another module/migration."""
    for candidate_tables in (
        getattr(getattr(db, "bind", None), "metadata", None),
        getattr(__import__("app.models", fromlist=["Base"]), "Base").metadata,
    ):
        tables = getattr(candidate_tables, "tables", None)
        if not tables:
            continue
        candidates = [
            table
            for name, table in tables.items()
            if "wrong" in name.lower() and "review" in name.lower()
            and any(column.name == "wrong_question_id" for column in table.columns)
        ]
        if not candidates:
            continue
        table = sorted(candidates, key=lambda item: len(item.columns))[0]
        try:
            from sqlalchemy.orm import declarative_base

            Base = declarative_base()
            return type(
                "WrongReviewRecord",
                (Base,),
                {"__table__": table, "__mapper_args__": {"extend_existing": True}},
            )
        except Exception:
            return None
    return None


def _active_history_model(db: Session) -> type[Any] | None:
    return _history_model(db) or _history_model_from_metadata(db)


def _history_model_from_metadata(db: Session) -> type[Any] | None:
    """Find a wrong-review table introduced by parallel schema migrations."""
    bind = getattr(db, "bind", None)
    metadata = getattr(getattr(bind, "metadata", None), "tables", None)
    if not metadata:
        return None
    candidates = [
        table
        for name, table in metadata.items()
        if "wrong" in name.lower() and "review" in name.lower()
        and any(column.name == "wrong_question_id" for column in table.columns)
    ]
    if not candidates:
        return None
    table = sorted(candidates, key=lambda item: len(item.columns))[0]
    try:
        from sqlalchemy.orm import declarative_base

        Base = declarative_base()
        return type(
            "WrongReviewRecord",
            (Base,),
            {"__table__": table, "__mapper_args__": {"extend_existing": True}},
        )
    except Exception:
        return None


def _active_history_model(db: Session) -> type[Any] | None:
    return _history_model(db) or _history_model_from_metadata(db)


def _review_history(db: Session, wrong_question_id: int) -> list[Any]:
    model = _history_model(db) or _history_model_from_metadata(db)
    if model is None:
        return []
    try:
        return list(
            db.scalars(
                select(model)
                .where(model.wrong_question_id == wrong_question_id)
                .order_by(model.reviewed_at.asc(), model.id.asc())
            )
        )
    except Exception:
        return []


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    return value.isoformat() + "Z" if getattr(value, "tzinfo", None) is None else value.isoformat()


def _safe_score(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _mastery(score: float | None, consecutive_correct: int) -> str:
    if score is None:
        return "mastered" if consecutive_correct >= 3 else ("reviewing" if consecutive_correct else "unmastered")
    if score >= 0.85 and consecutive_correct >= 2:
        return "mastered"
    if score >= 0.5:
        return "reviewing"
    return "unmastered"


def _resolve_question_id(db: Session, value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if text.isdigit():
        return int(text)
    row = db.scalar(select(Question).where(Question.qid == text))
    return row.id if row is not None else None


def record_wrong(
    db: Session,
    user_id: int,
    question_id: int | str | None = None,
    reason: str | None = None,
    resolved: bool = False,
    correct: bool | None = None,
    ai_cause: str | None = None,
    wrong_again: bool | None = None,
) -> WrongQuestion:
    """Idempotently increment wrong_count; never delete on later success."""
    question_id = _resolve_question_id(db, question_id)
    question = db.get(Question, question_id) if question_id is not None else None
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
            user_id=user_id,
            question_id=question_id,
            qid=question.qid,
            wrong_count=0,
            resolved=False,
        )
        db.add(row)
        db.flush()
    row.wrong_count = int(row.wrong_count or 0) + 1
    row.last_wrong_at = _now()
    row.resolved = bool(resolved)
    if reason:
        row.reason = reason
    _set_attr(row, "ai_cause", ai_cause)
    _set_attr(row, "last_review_outcome", "wrong" if correct is not True else "correct")
    _set_attr(row, "mastery_status", "unmastered")
    current = _safe_score(getattr(row, "mastery_score", None))
    _set_attr(row, "mastery_score", min(current or 0.0, 0.49))
    _set_attr(row, "mastered_at", None)
    db.flush()
    return row


def mark_reviewed(
    db: Session,
    user_id: int,
    wrong_id: int,
    *,
    correct: bool | None = None,
    reason: str | None = None,
    note: str | None = None,
    wrong_again: bool | None = None,
    mastery_score: float | None = None,
) -> WrongQuestion:
    """Record one review attempt and update mastery without deleting history."""
    row = db.scalar(
        select(WrongQuestion).where(
            WrongQuestion.id == wrong_id, WrongQuestion.user_id == user_id
        )
    )
    if row is None:
        from app.errors import NotFoundError

        raise NotFoundError("wrong question not found")
    now = _now()
    if wrong_again is None and correct is not None:
        wrong_again = not correct
    history_model = _history_model(db) or _history_model_from_metadata(db)
    if history_model is not None:
        try:
            columns = history_model.__table__.columns
            values = {
                "wrong_question_id": row.id,
                "user_id": user_id,
                "question_id": row.question_id,
                "reviewed_at": now,
                "correct": correct,
                "reason": reason,
                "note": note,
                "wrong_again": wrong_again,
                "mastery_score": mastery_score,
            }
            db.add(history_model(**{k: v for k, v in values.items() if k in columns}))
            db.flush()
        except Exception:
            db.rollback()
    rows = _review_history(db, row.id)
    consecutive = 0
    for item in reversed(rows):
        if getattr(item, "correct", None):
            consecutive += 1
        else:
            break
    if correct:
        consecutive += 1
    else:
        consecutive = 0
    if mastery_score is None:
        base = _safe_score(getattr(row, "mastery_score", None)) or 0.0
        mastery_score = min(1.0, base + (0.25 if correct else -0.1))
    mastery_score = max(0.0, min(1.0, float(mastery_score)))
    status = _mastery(mastery_score, consecutive)
    row.last_reviewed_at = now
    if reason:
        row.reason = reason
    if note:
        _set_attr(row, "review_note", note)
    _set_attr(row, "correct", correct)
    _set_attr(row, "note", note)
    _set_attr(row, "wrong_again", wrong_again)
    _set_attr(row, "last_review_outcome", "correct" if correct else "wrong")
    _set_attr(row, "mastery_score", mastery_score)
    _set_attr(row, "mastery_status", status)
    if status == "mastered" and correct:
        _set_attr(row, "mastered_at", now)
        row.resolved = True
    elif wrong_again:
        row.resolved = False
    db.flush()
    return row


def review_question(
    db: Session,
    user_id: int,
    wrong_id: int,
    *,
    answer: Any = None,
    correct: bool | None = None,
    reason: str | None = None,
    note: str | None = None,
    mastered: bool | None = None,
    mastery_score: float | None = None,
) -> WrongQuestion:
    """Compatibility review entry point; success never removes the wrong item."""
    return mark_reviewed(
        db,
        user_id,
        wrong_id,
        correct=correct,
        reason=reason,
        note=note,
        wrong_again=(False if correct else True) if correct is not None else None,
        mastery_score=mastery_score,
    )


def wrong_detail(db: Session, user_id: int, wrong_id: int) -> dict[str, Any]:
    row = db.scalar(
        select(WrongQuestion)
        .options(selectinload(WrongQuestion.question))
        .where(WrongQuestion.id == wrong_id, WrongQuestion.user_id == user_id)
    )
    if row is None:
        from app.errors import NotFoundError

        raise NotFoundError("wrong question not found")
    history = [
        {
            "id": getattr(item, "id", None),
            "reviewed_at": _iso(getattr(item, "reviewed_at", None)),
            "correct": getattr(item, "correct", None),
            "reason": getattr(item, "reason", None),
            "note": getattr(item, "note", None),
            "wrong_again": getattr(item, "wrong_again", None),
            "mastery_score": _safe_score(getattr(item, "mastery_score", None)),
        }
        for item in _review_history(db, row.id)
    ]
    return {
        "id": row.id,
        "question_id": row.question_id,
        "qid": row.qid,
        "stem": row.question.stem if row.question else None,
        "wrong_count": row.wrong_count,
        "reason": row.reason,
        "ai_cause": getattr(row, "ai_cause", None),
        "mastery_status": getattr(row, "mastery_status", None),
        "mastery_score": _safe_score(getattr(row, "mastery_score", None)),
        "mastered_at": _iso(getattr(row, "mastered_at", None)),
        "last_review_outcome": getattr(row, "last_review_outcome", None),
        "last_wrong_at": _iso(row.last_wrong_at),
        "last_reviewed_at": _iso(row.last_reviewed_at),
        "resolved": row.resolved,
        "history": history,
    }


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


def review_queue(db: Session, user_id: int, limit: int = 20) -> list[dict[str, Any]]:
    rows = list_wrong(db, user_id, include_resolved=True)
    now = _now()
    due: list[tuple[float, WrongQuestion]] = []
    for row in rows:
        # More past errors and lower mastery bring the item forward.
        score = _safe_score(getattr(row, "mastery_score", None))
        days = min(2 ** max(0, int(row.wrong_count or 1) - 1), 30)
        if score is not None:
            days = max(0, int(days * (1.0 - score)))
        if getattr(row, "mastery_status", None) == "mastered":
            days = max(days, 30)
        due_at = (row.last_reviewed_at or row.last_wrong_at or now) + timedelta(days=days)
        if due_at <= now:
            due.append((due_at.timestamp() - int(row.wrong_count or 0), row))
    due.sort(key=lambda pair: pair[0])
    return [
        {
            "id": row.id,
            "qid": row.qid,
            "question_id": row.question_id,
            "wrong_count": row.wrong_count,
            "due_at": _iso(row.last_reviewed_at or row.last_wrong_at or now),
            "reason": row.reason,
            "ai_cause": getattr(row, "ai_cause", None),
            "mastery_status": getattr(row, "mastery_status", None),
            "mastery_score": _safe_score(getattr(row, "mastery_score", None)),
        }
        for _, row in due[:limit]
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
