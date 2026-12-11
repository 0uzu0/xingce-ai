"""Practice, exam and scoring services with immutable answer snapshots."""
from __future__ import annotations

import json
import random
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    ExamPaper,
    ExamSession,
    ExamSessionQuestion,
    Favorite,
    PaperQuestion,
    Question,
    QuestionKnowledge,
    QuestionVersion,
    StudyRecord,
    UserAnswer,
    WrongQuestion,
)
from app.observability import log_event
from app.schemas import ExamGenerateRequest, SessionCreateRequest

ACCURACY_WEIGHTS = {"correct": 1.0, "wrong": 0.0}
DEFAULT_EXAM_MINUTES = 120
PRACTICE_MODES = {
    "sequential",
    "random",
    "point",
    "paper",
    "wrong",
    "favorite",
    "practice",
    "exam",
}


def _now() -> datetime:
    """Naive UTC for SQLite DateTime columns (UTC regardless of host timezone)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _dt(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None) if value.tzinfo else value
    text = str(value).strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed


def _set_attr(row: Any, name: str, value: Any) -> None:
    """Tolerate parallel schema rollouts; new columns may not exist yet."""
    if hasattr(row, name):
        setattr(row, name, value)


def _normalized_mode(requested: Any, fallback: str = "sequential") -> str:
    mode = str(requested or fallback).strip().lower()
    return mode if mode in PRACTICE_MODES else fallback


def _deadline_passed(session: ExamSession, now: datetime | None = None) -> bool:
    """Server-side expiry; deadline values are stored in naive UTC."""
    deadline = _dt(getattr(session, "deadline_at", None))
    return bool(deadline and (now or _now()) >= deadline)


def _normalize(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        return "".join(sorted(str(v).strip().upper() for v in value))
    return str(value).strip().upper()


def grade_answer(answer: Any, gold: str | None) -> bool:
    """Exact normalized slot matching; multi-select order irrelevant."""
    return bool(gold) and _normalize(answer) == _normalize(gold)


def _version_for(db: Session, question: Question) -> QuestionVersion | None:
    return db.scalar(
        select(QuestionVersion)
        .where(QuestionVersion.question_id == question.id)
        .order_by(QuestionVersion.version_no.desc())
    )


def _snapshot(version: QuestionVersion | None, question: Question) -> dict[str, Any]:
    if version is not None:
        answer_snapshot = version.answer_snapshot or {}
        answer = (
            answer_snapshot.get("answer", question.answer)
            if isinstance(answer_snapshot, dict)
            else question.answer
        )
        return {
            "qid": question.qid,
            "question_version_id": version.id,
            "version_no": version.version_no,
            "content": version.content_json,
            "content_json": version.content_json,
            "answer": answer,
            "explanation": version.explanation_snapshot or question.explanation,
        }
    return {
        "qid": question.qid,
        "question_version_id": None,
        "version_no": None,
        "content": {"stem": question.stem, "options": question.options_json},
        "content_json": {"stem": question.stem, "options": question.options_json},
        "answer": question.answer,
        "explanation": question.explanation,
    }


def _dedupe(questions: list[Question]) -> list[Question]:
    seen: set[int] = set()
    result: list[Question] = []
    for question in questions:
        if question.id not in seen:
            seen.add(question.id)
            result.append(question)
    return result


def _attach_questions(db: Session, session: ExamSession, questions: list[Question], mode: str) -> None:
    """Persist immutable question order and version snapshots for a session."""
    for seq, question in enumerate(questions, start=1):
        version = _version_for(db, question)
        db.add(
            ExamSessionQuestion(
                session_id=session.id,
                question_id=question.id,
                question_version_id=version.id if version else None,
                seq=seq,
                answer=None,
                answer_snapshot={"mode": mode, **_snapshot(version, question)},
                is_correct=None,
                marked=False,
                time_spent_seconds=None,
            )
        )
    _set_attr(session, "total_questions", len(questions))
    _set_attr(session, "current_index", 0)


def _select_mode_questions(
    db: Session, user_id: int, request: SessionCreateRequest, mode: str
) -> list[Question]:
    """Resolve the question pool for one of the six practice modes."""
    limit = int(getattr(request, "limit", None) or getattr(request, "total_questions", None) or 10)
    limit = max(1, min(limit, 200))

    if mode == "paper":
        paper_id = getattr(request, "paper_id", None)
        if paper_id is None:
            from app.errors import BadRequestError

            raise BadRequestError("paper_id is required for paper practice mode")
        occurrences = list(
            db.scalars(
                select(PaperQuestion)
                .options(selectinload(PaperQuestion.question))
                .where(PaperQuestion.paper_id == paper_id)
                .order_by(PaperQuestion.seq, PaperQuestion.id)
            )
        )
        questions = _dedupe(
            [item.question for item in occurrences if getattr(item, "question", None) is not None]
        )
        selected = questions[:limit]
        if not selected:
            from app.errors import NotFoundError

            raise NotFoundError("no questions available for the requested paper")
        return selected

    if mode in ("wrong", "favorite"):
        model = WrongQuestion if mode == "wrong" else Favorite
        rows = list(
            db.scalars(
                select(model)
                .where(model.user_id == user_id)
                .order_by(model.id.desc())
            )
        )
        requested_qids = {
            str(v) for v in (getattr(request, "qids", None) or []) if str(v)
        }
        candidates = [db.get(Question, row.question_id) for row in rows]
        candidate_questions = [q for q in _dedupe([q for q in candidates if q is not None]) if not requested_qids or q.qid in requested_qids]
        if not candidate_questions and requested_qids:
            candidate_questions = list(
                db.scalars(
                    select(Question).where(
                        Question.qid.in_(requested_qids), Question.status == "active"
                    ).order_by(Question.id)
                )
            )
        if not candidate_questions:
            from app.errors import NotFoundError

            raise NotFoundError(f"no {mode} questions for this user")
        selected = candidate_questions[:limit]
        if bool(getattr(request, "shuffle", False)):
            random.shuffle(selected)
        return selected

    stmt = select(Question).where(Question.status == "active")
    if mode == "point":
        point = (
            getattr(request, "knowledge_point", None)
            or getattr(request, "point", None)
            or getattr(request, "second_level", None)
        )
        if not point and getattr(request, "qid", None):
            seed = db.scalar(select(Question).where(Question.qid == request.qid))
            point = seed.second_level if seed else None
        if not point:
            from app.errors import BadRequestError

            raise BadRequestError("knowledge point or second_level is required for point mode")
        linked = select(QuestionKnowledge.question_id).where(
            or_(
                QuestionKnowledge.point_id == point,
                QuestionKnowledge.qid == point,
                QuestionKnowledge.point_id.in_(
                    select(QuestionKnowledge.point_id).where(QuestionKnowledge.qid == point)
                ),
            )
        )
        stmt = stmt.where(
            or_(
                Question.id.in_(linked),
                Question.second_level == point,
                Question.module == point,
            )
        )
    else:
        if getattr(request, "module", None):
            stmt = stmt.where(Question.module == request.module)
        if getattr(request, "second_level", None):
            stmt = stmt.where(Question.second_level == request.second_level)

    qid = getattr(request, "qid", None)
    qids = getattr(request, "qids", None)
    if qid:
        stmt = stmt.where(Question.qid == qid)
    if qids:
        stmt = stmt.where(Question.qid.in_(qids))

    if mode == "sequential":
        stmt = stmt.order_by(Question.id, Question.qid)
    elif mode == "random" or bool(getattr(request, "shuffle", False)):
        stmt = stmt.order_by(func.random())
    else:
        stmt = stmt.order_by(Question.id)
    questions = list(db.scalars(stmt.limit(limit)))
    if not questions:
        from app.errors import NotFoundError

        raise NotFoundError("no questions match the requested filters")
    return questions



def get_session(db: Session, session_id: int, user_id: int) -> ExamSession:
    from app.errors import NotFoundError

    session = db.scalar(
        select(ExamSession)
        .options(selectinload(ExamSession.session_questions).selectinload(ExamSessionQuestion.question))
        .where(ExamSession.id == session_id, ExamSession.user_id == user_id)
    )
    if session is None:
        raise NotFoundError("session not found")
    return session


def session_detail(db: Session, user_id: int, session_id: int, *, include_finish: bool = False) -> dict[str, Any]:
    """Exam session state with server-authoritative timing and answer sheet."""
    session = get_session(db, session_id, user_id)
    if _deadline_passed(session) and session.status not in ("submitted", "graded"):
        submit_session(db, user_id, session_id, reason="deadline", auto_submitted=True)
        session = get_session(db, session_id, user_id)
    items = list(
        db.scalars(
            select(ExamSessionQuestion)
            .where(ExamSessionQuestion.session_id == session.id)
            .order_by(ExamSessionQuestion.seq)
        )
    )
    from app import serialization

    now = _now()
    deadline = _dt(getattr(session, "deadline_at", None))
    remaining = max(0, int((deadline - now).total_seconds())) if deadline else None
    return {
        "id": session.id,
        "session_id": session.id,
        "user_id": session.user_id,
        "paper_id": session.paper_id,
        "status": "auto_submitted" if getattr(session, "auto_submitted", False) else session.status,
        "mode": session.mode,
        "requested_mode": getattr(session, "requested_mode", None) or session.mode,
        "mode_source": getattr(session, "requested_mode_source", None),
        "server_now": now.isoformat() + "Z",
        "started_at": session.started_at,
        "finished_at": session.finished_at,
        "deadline_at": deadline,
        "duration_seconds": getattr(session, "duration_seconds", None),
        "remaining_seconds": remaining,
        "total_questions": len(items),
        "current_index": getattr(session, "current_index", 0) or 0,
        "finish_token": getattr(session, "finish_token", None) if include_finish else None,
        "auto_submitted": bool(getattr(session, "auto_submitted", False)),
        "answer_sheet": [
            {
                "seq": item.seq,
                "question_id": item.question_id,
                "question_version_id": getattr(item, "question_version_id", None),
                "answer": item.answer,
                "answer_snapshot": item.answer_snapshot,
                "time_spent_seconds": getattr(item, "time_spent_seconds", None),
                "marked": bool(getattr(item, "marked", False)),
            }
            for item in items
        ],
        "marked": [item.seq for item in items if getattr(item, "marked", False)],
        "version": (items[0].answer_snapshot or {}).get("version_no") if items else None,
        "snapshot": items[0].answer_snapshot if items else None,
        "questions": [
            {
                "id": item.id,
                "session_question_id": item.id,
                "question_id": item.question_id,
                "qid": item.question.qid if getattr(item, "question", None) else None,
                "seq": item.seq,
                "answer": item.answer,
                "is_correct": item.is_correct,
                "answered_at": item.answered_at,
                "question_version_id": getattr(item, "question_version_id", None),
                "answer_snapshot": item.answer_snapshot,
                "time_spent_seconds": getattr(item, "time_spent_seconds", None),
                "marked": bool(getattr(item, "marked", False)),
                "question": {
                    **serialization.question_payload(item.question),
                    "answer": None,
                    "explanation": None,
                }
                if getattr(item, "question", None) is not None
                else None,
            }
            for item in items
        ],
        "score_json": session.score_json,
    }
def _resolve_item(session: ExamSession, question_id: int | None = None) -> ExamSessionQuestion:
    ordered = sorted(session.session_questions, key=lambda item: item.seq)
    if question_id is not None and question_id > 0:
        item = next((q for q in ordered if q.question_id == question_id), None)
        if item is None:
            from app.errors import NotFoundError

            raise NotFoundError("question is not part of this session")
        return item
    index = max(0, min(int(getattr(session, "current_index", 0) or 0), len(ordered) - 1)) if ordered else 0
    if not ordered:
        from app.errors import NotFoundError

        raise NotFoundError("question is not part of this session")
    return ordered[index]


def autosave_answer(
    db: Session,
    user_id: int,
    session_id: int,
    question_id: int | None = None,
    answer: Any = None,
    time_spent_seconds: int | None = None,
    marked: bool | None = None,
    idempotency_key: str | None = None,
    answer_version: Any = None,
) -> dict[str, Any]:
    """Persist an answer with version snapshot, validation and grading.

    ``idempotency_key`` makes retried autosaves safe: a repeated key returns the
    original result without writing another StudyRecord / AnswerEvent.
    """
    from app.errors import BadRequestError
    from app.services import grading_service

    session = get_session(db, session_id, user_id)
    if session.status == "submitted" or session.finished_at is not None:
        raise BadRequestError("session is already submitted")
    if _deadline_passed(session):
        submit_session(db, user_id, session_id, reason="deadline", auto_submitted=True)
        raise BadRequestError("exam deadline reached; session was submitted")
    item = _resolve_item(session, question_id)
    question = db.get(Question, item.question_id)
    if question is None:
        from app.errors import NotFoundError

        raise NotFoundError("question not found")

    key = str(idempotency_key or "").strip()
    if key:
        snapshot = dict(item.answer_snapshot or {})
        if snapshot.get("idempotency_key") == key:
            return {
                "session_id": session_id,
                "question_id": question.id,
                "qid": question.qid,
                "answer": item.answer,
                "correct": item.is_correct,
                "is_correct": item.is_correct,
                "marked": bool(getattr(item, "marked", False)),
                "idempotent": True,
                "saved": True,
            }

    normalized = grading_service.validate_answer_format(answer, question)
    snapshot = dict(item.answer_snapshot or _snapshot(_version_for(db, question), question))
    gold = snapshot.get("answer")
    if isinstance(gold, dict):
        gold = gold.get("answer")
    if gold is None:
        gold = question.answer
    is_correct = grading_service.grade_item(normalized, gold)
    if time_spent_seconds is not None:
        snapshot["time_spent_seconds"] = time_spent_seconds
        _set_attr(item, "time_spent_seconds", time_spent_seconds)
    if answer_version is not None:
        snapshot["answer_version"] = str(answer_version)
    if marked is not None:
        _set_attr(item, "marked", bool(marked))
        snapshot["marked"] = bool(marked)
    if key:
        snapshot["idempotency_key"] = key
    snapshot.update({"answer": normalized, "correct_answer": gold, "is_correct": is_correct})

    item.answer = normalized
    item.is_correct = is_correct
    item.answered_at = _now()
    item.answer_snapshot = snapshot
    _set_attr(session, "current_index", item.seq)

    existing = db.scalar(
        select(UserAnswer).where(
            UserAnswer.user_id == user_id,
            UserAnswer.session_id == session_id,
            UserAnswer.question_id == question.id,
        )
    )
    if existing is None:
        existing = UserAnswer(
            user_id=user_id,
            question_id=question.id,
            session_id=session_id,
            question_version_id=item.question_version_id,
            qid=question.qid,
        )
        db.add(existing)
    existing.answer = normalized
    existing.answer_snapshot = snapshot
    existing.is_correct = is_correct
    if time_spent_seconds is not None:
        existing.time_spent_seconds = time_spent_seconds
    db.add(
        StudyRecord(
            user_id=user_id,
            question_id=question.id,
            activity="practice_answer",
            answer=normalized,
            is_correct=bool(is_correct),
            duration_seconds=time_spent_seconds,
            created_at=_now(),
        )
    )
    db.flush()
    metadata = {"phase": "autosave"}
    if key:
        metadata["idempotency_key"] = key
    if answer_version is not None:
        metadata["answer_version"] = str(answer_version)
    grading_service.record_answer_event(
        db,
        user_id=user_id,
        session=session,
        item=item,
        answer=normalized,
        is_correct=is_correct,
        time_spent_seconds=time_spent_seconds,
        metadata=metadata,
    )
    if is_correct is False:
        from app.services.review_service import record_wrong

        record_wrong(db, user_id, question.id, reason="practice", correct=False)
        db.flush()
    log_event(
        "INFO",
        "answer_saved",
        db,
        user_id=user_id,
        session_id=session_id,
        question_id=question.id,
        has_gold=bool(gold),
    )
    return {
        "session_id": session_id,
        "question_id": question.id,
        "qid": question.qid,
        "answer": normalized,
        "correct": is_correct,
        "is_correct": is_correct,
        "marked": bool(getattr(item, "marked", False)),
        "saved": True,
    }


def mark_question(
    db: Session,
    user_id: int,
    session_id: int,
    question_id: int,
    marked: bool,
    time_spent_seconds: int | None = None,
) -> dict[str, Any]:
    """Answer-sheet mark / flag persistence, independent of answer grading."""
    session = get_session(db, session_id, user_id)
    if session.status == "submitted" or session.finished_at is not None:
        from app.errors import BadRequestError

        raise BadRequestError("session is already submitted")
    item = _resolve_item(session, question_id)
    snapshot = dict(item.answer_snapshot or {})
    _set_attr(item, "marked", bool(marked))
    snapshot["marked"] = bool(marked)
    if time_spent_seconds is not None:
        snapshot["time_spent_seconds"] = time_spent_seconds
        _set_attr(item, "time_spent_seconds", time_spent_seconds)
    item.answer_snapshot = snapshot
    db.flush()
    return {
        "session_id": session_id,
        "question_id": item.question_id,
        "marked": bool(marked),
        "time_spent_seconds": time_spent_seconds,
        "saved": True,
    }


def finish_practice(db: Session, user_id: int, session_id: int) -> ExamSession:
    session = get_session(db, session_id, user_id)
    if session.status != "finished" and session.status != "submitted":
        answers = [q for q in session.session_questions if q.answer is not None]
        correct = sum(1 for q in answers if q.is_correct)
        session.score_json = {
            "answered": len(answers),
            "correct": correct,
            "accuracy": correct / len(answers) if answers else 0.0,
        }
        session.status = "finished"
        session.finished_at = _now()
    return session


def start_practice(db: Session, user_id: int, request: SessionCreateRequest) -> ExamSession:
    """Start an independent session for any of the six practice modes."""
    from app.errors import BadRequestError

    raw_mode = getattr(request, "mode", None) or getattr(request, "requested_mode", None) or "sequential"
    requested_mode = str(getattr(request, "requested_mode", None) or raw_mode).strip().lower()
    if requested_mode not in PRACTICE_MODES:
        requested_mode = "sequential"
    mode = requested_mode
    if mode == "practice":
        mode = "sequential"
    paper_id = getattr(request, "paper_id", None)
    questions = _select_mode_questions(db, user_id, request, mode)
    if not questions:
        raise BadRequestError("no questions match the requested filters")
    session = ExamSession(user_id=user_id, paper_id=paper_id, status="in_progress", mode=mode)
    _set_attr(session, "requested_mode", requested_mode)
    _set_attr(session, "requested_mode_source", "explicit" if getattr(request, "requested_mode", None) else "legacy")
    db.add(session)
    db.flush()
    _attach_questions(db, session, questions, mode)
    db.flush()
    log_event("INFO", "practice_started", db, user_id=user_id, session_id=session.id, mode=mode, questions=len(questions))
    return session


def _paper_duration_seconds(paper: ExamPaper | None) -> tuple[int | None, bool]:
    """Return (duration, official) from real paper metadata only."""
    if paper is None:
        return None, False
    config = dict(getattr(paper, "config_json", None) or {})
    for key in ("duration_seconds", "exam_duration_seconds", "time_limit_seconds"):
        value = config.get(key)
        if value:
            try:
                return max(60, int(value)), True
            except (TypeError, ValueError):
                pass
    for key, multiplier in (("estimated_minutes", 60), ("duration_minutes", 60), ("duration", 60)):
        value = config.get(key)
        if value:
            try:
                return max(60, int(value) * multiplier), True
            except (TypeError, ValueError):
                pass
    return None, False


def create_exam(db: Session, user_id: int, request: ExamGenerateRequest) -> ExamSession:
    from app.errors import BadRequestError

    stmt = select(PaperQuestion).options(selectinload(PaperQuestion.question))
    if request.paper_id is not None:
        stmt = stmt.where(PaperQuestion.paper_id == request.paper_id)
    if request.module:
        stmt = stmt.join(Question, PaperQuestion.question_id == Question.id).where(
            Question.module == request.module
        )
    occurrences = list(db.scalars(stmt.order_by(PaperQuestion.seq, PaperQuestion.id)))
    if not occurrences:
        if request.paper_id is not None:
            raise BadRequestError("no questions available for the requested exam")
        occurrences = list(
            db.scalars(
                select(Question)
                .where(Question.status == "active")
                .order_by(Question.id)
                .limit(max(request.question_count, 1))
            )
        )
    if not occurrences:
        raise BadRequestError("no questions available for the requested exam")
    questions = _dedupe(
        [
            (item.question if hasattr(item, "question") else item)
            for item in occurrences
            if getattr(item, "question", None) is not None or not hasattr(item, "question")
        ]
    )
    if bool(getattr(request, "shuffle", True)):
        random.Random(request.seed or 0).shuffle(questions)
    else:
        questions.sort(key=lambda q: q.id)
    count = int(getattr(request, "total_questions", None) or request.question_count)
    selected = questions[: max(1, count)]
    paper_id = request.paper_id or (
        selected[0].paper_id if hasattr(selected[0], "paper_id") else None
    )
    paper = db.get(ExamPaper, paper_id) if paper_id else None
    duration, official = _paper_duration_seconds(paper)
    requested_duration = None
    for key in ("duration_seconds", "exam_duration_seconds"):
        value = getattr(request, key, None)
        if value is None:
            request_data = getattr(request, "__dict__", {})
            value = request_data.get(key)
        if value is not None:
            requested_duration = value
            break
    if requested_duration is None:
        for key in ("duration_minutes", "estimated_minutes"):
            requested_minutes = getattr(request, key, None)
            if requested_minutes is None:
                requested_minutes = getattr(request, "__dict__", {}).get(key)
            if requested_minutes is not None:
                try:
                    requested_duration = max(1, int(float(requested_minutes) * 60))
                except (TypeError, ValueError):
                    requested_duration = None
                break
    if requested_duration is None:
        deadline_offset = getattr(request, "deadline_at", None)
        if isinstance(deadline_offset, (int, float)) and not isinstance(deadline_offset, bool):
            requested_duration = deadline_offset
    if requested_duration is not None:
        try:
            duration = max(1, int(float(requested_duration)))
            official = False
        except (TypeError, ValueError):
            pass
    if duration is None or duration <= 0:
        duration = DEFAULT_EXAM_MINUTES * 60
    session = ExamSession(user_id=user_id, paper_id=paper_id, status="in_progress", mode="exam")
    _set_attr(session, "requested_mode", "exam")
    _set_attr(session, "deadline_at", _now() + timedelta(seconds=duration))
    _set_attr(session, "finish_token", uuid.uuid4().hex)
    session.duration_seconds = duration
    db.add(session)
    db.flush()
    _attach_questions(db, session, selected, "exam")
    db.flush()
    if not official:
        log_event("INFO", "exam_duration_default", db, session_id=session.id, source="default", duration_seconds=duration)
    log_event("INFO", "exam_created", db, user_id=user_id, session_id=session.id, paper_id=paper_id, questions=len(selected))
    return session


def build_exam_report(db: Session, user_id: int, session_id: int, *, include_finish: bool = False) -> dict[str, Any]:
    session = get_session(db, session_id, user_id)
    from app.services import grading_service

    stored = grading_service.stored_report(db, session_id)
    if stored is not None:
        if include_finish:
            stored["finish_token"] = getattr(session, "finish_token", None)
        return stored
    answers = list(
        db.scalars(
            select(ExamSessionQuestion)
            .options(selectinload(ExamSessionQuestion.question))
            .where(ExamSessionQuestion.session_id == session.id)
            .order_by(ExamSessionQuestion.seq)
        )
    )
    items = []
    correct = 0
    answered = 0
    for item in answers:
        snapshot = dict(item.answer_snapshot or {})
        gold = snapshot.get("answer")
        if isinstance(gold, dict):
            gold = gold.get("answer")
        if gold is None and item.question:
            gold = item.question.answer
        is_correct = bool(item.is_correct)
        answered += int(item.answer is not None)
        correct += int(is_correct)
        items.append(
            {
                "seq": item.seq,
                "question_id": item.question_id,
                "qid": item.question.qid if item.question else snapshot.get("qid"),
                "stem": (item.question.stem if item.question else (snapshot.get("content") or {}).get("stem")),
                "answer": item.answer,
                "correct_answer": gold,
                "is_correct": is_correct,
                "explanation": snapshot.get("explanation")
                or (item.question.explanation if item.question else None),
                "answer_snapshot": snapshot,
                "module": item.question.module if item.question else None,
                "second_level": item.question.second_level if item.question else None,
                "difficulty": item.question.difficulty if item.question else None,
                "answered_at": item.answered_at,
                "time_spent_seconds": getattr(item, "time_spent_seconds", None) or snapshot.get("time_spent_seconds"),
                "marked": bool(getattr(item, "marked", False)),
                "question_version_id": item.question_version_id,
                "version_no": snapshot.get("version_no"),
            }
        )
    report = {
        "session_id": session.id,
        "paper_id": session.paper_id,
        "total": len(answers),
        "answered": answered,
        "correct": correct,
        "accuracy": correct / len(answers) if answers else 0.0,
        "has_score_rule": _score_rule(db, session),
        "items": items,
        "score": None,
        "score_json": {},
        "mode": session.mode,
        "requested_mode": getattr(session, "requested_mode", session.mode),
        "duration_seconds": session.duration_seconds,
        "deadline_at": _dt(getattr(session, "deadline_at", None)),
        "finish_reason": getattr(session, "finish_reason", None),
        "auto_submitted": bool(getattr(session, "auto_submitted", False)),
    }
    if session.status == "submitted" or session.finished_at is not None:
        report["score"] = None if not report["has_score_rule"] else float(correct)
        report["score_json"] = {"score": float(correct)} if report["has_score_rule"] else {}
    return report


def _score_rule(db: Session, session: ExamSession) -> bool:
    if session.paper_id is None:
        return False
    paper = db.get(ExamPaper, session.paper_id)
    config = dict(getattr(paper, "config_json", None) or {})
    return bool(config.get("score_rule") or config.get("scoring_rules") or config.get("score"))


def _duplicate_report(
    db: Session, session: ExamSession, user_id: int
) -> dict[str, Any] | None:
    from app.services import grading_service

    stored = grading_service.stored_report(db, session.id)
    if stored is None:
        return None
    stored["finish_token"] = getattr(session, "finish_token", None)
    return stored


def submit_session(
    db: Session,
    user_id: int,
    session_id: int,
    *,
    finish_token: str | None = None,
    reason: str | None = None,
    auto_submitted: bool = False,
) -> dict[str, Any]:
    """Server-side submission; live retries with a finish_token are idempotent."""
    from app.errors import ConflictError

    session = get_session(db, session_id, user_id)
    existing_token = getattr(session, "finish_token", None)
    supplied_token = str(finish_token or "").strip() if finish_token else None
    expected_token = supplied_token or existing_token
    if session.status == "submitted" or session.finished_at is not None:
        duplicate = _duplicate_report(db, session, user_id)
        if duplicate is not None and (
            (supplied_token and existing_token == supplied_token)
            or (not supplied_token and not expected_token)
        ):
            duplicate["finish_token"] = getattr(session, "finish_token", None)
            return duplicate
        raise ConflictError("session already submitted")

    if supplied_token and existing_token and supplied_token != existing_token:
        raise ConflictError("finish_token does not match this session")
    if _deadline_passed(session):
        auto_submitted = True
        reason = reason or "deadline"
    if expected_token is None:
        expected_token = uuid.uuid4().hex
    _set_attr(session, "finish_token", expected_token)
    _set_attr(session, "client_finish_token", supplied_token)
    _set_attr(session, "finish_reason", reason or ("deadline" if auto_submitted else "manual"))
    _set_attr(session, "auto_submitted", bool(auto_submitted))

    session.status = "submitted"
    session.finished_at = _now()
    if session.started_at:
        session.duration_seconds = max(
            0, int((session.finished_at - session.started_at).total_seconds())
        )

    has_score_rule = _score_rule(db, session)
    report = build_exam_report(db, user_id, session_id, include_finish=True)
    report["auto_submitted"] = bool(auto_submitted)
    report["finish_reason"] = reason or ("deadline" if auto_submitted else "manual")
    session.score_json = {
        "answered": report["answered"],
        "correct": report["correct"],
        "accuracy": report["accuracy"],
        "has_score_rule": has_score_rule,
    }
    db.flush()
    from app.services import grading_service

    grading_service.persist_report(db, user_id, report)
    log_event(
        "INFO",
        "session_submitted",
        db,
        user_id=user_id,
        session_id=session_id,
        correct=report["correct"],
        total=report["total"],
        has_score_rule=has_score_rule,
        auto_submitted=bool(auto_submitted),
    )
    # The initial submission carries finish metadata; later GET/report reads
    # return only the immutable stored report, preserving exact equality.
    result = build_exam_report(db, user_id, session_id, include_finish=True)
    result["auto_submitted"] = bool(auto_submitted)
    result["finish_reason"] = reason or ("deadline" if auto_submitted else "manual")
    return result
