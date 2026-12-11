"""Statistics computed directly from persisted user activity."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AnswerEvent, ExamSession, ExamSessionQuestion, Question, StudyRecord, WrongQuestion

MIN_SAMPLE = 3


def _range(db: Session, user_id: int, days: int | None, activity: str | None):
    stmt = select(StudyRecord).where(StudyRecord.user_id == user_id)
    if activity:
        stmt = stmt.where(StudyRecord.activity == activity)
    if days:
        cutoff = datetime.now() - timedelta(days=days)
        stmt = stmt.where(StudyRecord.created_at >= cutoff)
    return list(db.scalars(stmt))


def _round(value: float) -> float:
    return round(value, 4)


def _activities(record: Any) -> bool:
    return str(getattr(record, "activity", "") or "").endswith("_answer")


def _sample(answered: int) -> dict[str, Any]:
    return {"sample_size": answered, "sufficient_sample": answered >= MIN_SAMPLE, "insufficient_sample": answered < MIN_SAMPLE}


def user_stats(db: Session, user_id: int, days: int | None = None) -> dict[str, Any]:
    records = _range(db, user_id, days, None)
    answered = [r for r in records if _activities(r)]
    correct = sum(1 for r in answered if r.is_correct)

    daily_answered: Counter[str] = Counter()
    daily_correct: Counter[str] = Counter()
    daily_seconds: Counter[str] = Counter()
    for record in records:
        day = record.created_at.date().isoformat() if record.created_at else "unknown"
        if _activities(record):
            daily_answered[day] += 1
            if record.is_correct:
                daily_correct[day] += 1
        daily_seconds[day] += record.duration_seconds or 0
    daily = [
        {
            "date": day,
            "answered": daily_answered[day],
            "correct": daily_correct[day],
            "accuracy": _round(daily_correct[day] / daily_answered[day]) if daily_answered[day] else 0.0,
            "seconds": daily_seconds[day],
            "minutes": _round(daily_seconds[day] / 60),
            **_sample(daily_answered[day]),
        }
        for day in sorted(daily_answered.keys() | daily_seconds.keys())
    ]

    module_answered: Counter[str] = Counter()
    module_correct: Counter[str] = Counter()
    module_seconds: Counter[str] = Counter()
    point_answered: Counter[str] = Counter()
    point_correct: Counter[str] = Counter()
    point_seconds: Counter[str] = Counter()
    if answered:
        qids = {r.question_id for r in answered if r.question_id is not None}
        rows = list(db.scalars(select(Question).where(Question.id.in_(qids)))) if qids else []
        by_id = {q.id: q for q in rows}
        for record in answered:
            question = by_id.get(record.question_id)
            if question is None:
                continue
            module = question.module or "unknown"
            point = question.second_level or "unknown"
            seconds = record.duration_seconds or 0
            module_answered[module] += 1
            module_seconds[module] += seconds
            point_answered[point] += 1
            point_seconds[point] += seconds
            if record.is_correct:
                module_correct[module] += 1
                point_correct[point] += 1

    by_module = {
        module: _round(module_correct[module] / module_answered[module])
        for module in sorted(module_answered)
    }
    by_module_detail = [
        {
            "module": module,
            "answered": module_answered[module],
            "correct": module_correct[module],
            "accuracy": _round(module_correct[module] / module_answered[module]),
            "avg_seconds": _round(module_seconds[module] / module_answered[module]),
            **_sample(module_answered[module]),
        }
        for module in sorted(module_answered)
    ]
    weak_points = sorted(
        (
            {
                "point": point,
                "name": point,
                "answered": point_answered[point],
                "count": point_answered[point],
                "correct": point_correct[point],
                "accuracy": _round(point_correct[point] / point_answered[point]),
                "wrong": point_answered[point] - point_correct[point],
                "avg_seconds": _round(point_seconds[point] / point_answered[point]),
                **_sample(point_answered[point]),
            }
            for point in point_answered
        ),
        key=lambda item: (item["accuracy"], -item["wrong"]),
    )

    wrong_open = int(
        db.scalar(
            select(func.count())
            .select_from(WrongQuestion)
            .where(WrongQuestion.user_id == user_id, WrongQuestion.resolved.is_(False))
        )
        or 0
    )
    # Repeated errors: more than one persisted wrong occurrence per question.
    repeated = list(
        db.execute(
            select(WrongQuestion.question_id, func.count().label("times"))
            .where(WrongQuestion.user_id == user_id, WrongQuestion.wrong_count > 1)
            .group_by(WrongQuestion.question_id)
        )
    )
    sessions = int(
        db.scalar(
            select(func.count())
            .select_from(ExamSessionQuestion)
            .join(ExamSession, ExamSession.id == ExamSessionQuestion.session_id)
            .where(ExamSession.user_id == user_id, ExamSessionQuestion.answer.is_not(None))
        )
        or 0
    )
    total_seconds = sum(r.duration_seconds or 0 for r in records)
    return {
        "user_id": user_id,
        "range_days": days,
        "activities": len(records),
        "answered": len(answered),
        "correct": correct,
        "accuracy": _round(correct / len(answered)) if answered else 0.0,
        **_sample(len(answered)),
        "open_wrong_questions": wrong_open,
        "sessions": sessions,
        "answered_session_questions": sessions,
        "study_minutes": _round(total_seconds / 60),
        "total_seconds": total_seconds,
        "avg_seconds": _round(total_seconds / len(answered)) if answered else 0.0,
        "by_day": dict(sorted(daily_answered.items())),
        "by_module": by_module,
        "by_module_detail": by_module_detail,
        "daily": daily,
        "time_spent": {item["date"]: item["minutes"] for item in daily},
        "weak_points": weak_points,
        "repeated_errors": [
            {"question_id": row.question_id, "wrong_count": int(row.times)} for row in repeated
        ],
    }


def recommendations(db: Session, user_id: int, days: int | None = None) -> dict[str, Any]:
    """Structured training plan derived only from persisted data."""
    stats = user_stats(db, user_id, days)
    sample = _sample(stats["answered"])
    sample_sufficient = bool(sample["sufficient_sample"])
    weak = [item for item in stats["weak_points"] if sample_sufficient and item["count"] >= MIN_SAMPLE and item["accuracy"] < 0.7]
    slow = [
        item for item in stats["weak_points"]
        if sample_sufficient and item["count"] >= MIN_SAMPLE and item["avg_seconds"] >= 90
    ]
    repeated = stats["repeated_errors"]
    enough = sample_sufficient = sample["sufficient_sample"]
    if not enough:
        # With too little evidence only a conservative, clearly-labelled plan is allowed.
        weak, slow, repeated = [], [], []
    plan: list[dict[str, Any]] = []
    for item in weak[:3]:
        plan.append(
            {
                "stage": 1,
                "type": "point_drill",
                "point": item["point"],
                "mode": "point",
                "reason": f"正确率 {item['accuracy']:.0%}，样本 {item['count']} 题",
                "count": 10,
                "insufficient_sample": False,
            }
        )
    for item in slow[:2]:
        plan.append(
            {
                "stage": 2,
                "type": "timed_drill",
                "point": item["point"],
                "mode": "point",
                "reason": f"平均耗时 {item['avg_seconds']} 秒，样本 {item['count']} 题",
                "count": 5,
                "insufficient_sample": False,
            }
        )
    if repeated:
        plan.append(
            {
                "stage": 3,
                "type": "wrong_review",
                "question_ids": [row["question_id"] for row in repeated[:10]],
                "mode": "wrong",
                "reason": "反复错误题目",
                "count": min(len(repeated), 10),
                "insufficient_sample": False,
            }
        )
    if not plan:
        plan.append(
            {
                "stage": 1,
                "type": "foundation",
                "mode": "sequential",
                "reason": "暂无足够真实数据支撑薄弱点判断；建议继续基础练习",
                "count": 10,
                "insufficient_sample": True,
            }
        )
    sample = _sample(stats["answered"])
    sample_sufficient = sample["sufficient_sample"]
    return {
        "user_id": user_id,
        "generated_at": datetime.now().isoformat() + "Z",
        "sample": sample,
        "sample_size": sample["sample_size"],
        "answer_count": sample["sample_size"],
        "insufficient_sample": stats["insufficient_sample"],
        "insufficient_samples": stats["insufficient_sample"],
        "enough_samples": sample["sufficient_sample"],
        "sufficient_sample": sample["sufficient_sample"],
        "sample_count": sample["sample_size"],
        "basis": {
            "accuracy": stats["accuracy"],
            "weak_points": stats["weak_points"][:5],
            "avg_seconds": stats["avg_seconds"],
            "repeated_errors": repeated[:10],
        },
        "plan": plan,
    }
