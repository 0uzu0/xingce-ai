"""Practice, exam and scoring services with immutable answer snapshots."""
from __future__ import annotations

import json
import random
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    ExamPaper,
    ExamSession,
    ExamSessionQuestion,
    PaperQuestion,
    Question,
    QuestionVersion,
    StudyRecord,
    UserAnswer,
)
from app.observability import log_event
from app.schemas import ExamGenerateRequest, SessionCreateRequest

ACCURACY_WEIGHTS = {"correct": 1.0, "wrong": 0.0}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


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
    version = db.scalar(
        select(QuestionVersion)
        .where(QuestionVersion.question_id == question.id)
        .order_by(QuestionVersion.version_no.desc())
    )
    return version


def _snapshot(version: QuestionVersion | None, question: Question) -> dict[str, Any]:
    if version is not None:
        return {
            "question_version_id": version.id,
            "version_no": version.version_no,
            "content": version.content_json,
            "answer": (version.answer_snapshot or {}).get("answer", question.answer),
            "explanation": version.explanation_snapshot or question.explanation,
        }
    return {
        "question_version_id": None,
        "version_no": None,
        "content": {"stem": question.stem, "options": question.options_json},
        "answer": question.answer,
        "explanation": question.explanation,
    }


def _attach_questions(db: Session, session: ExamSession, questions: list[Question], mode: str) -> None:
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
            )
        )


def start_practice(db: Session, user_id: int, request: SessionCreateRequest) -> ExamSession:
    stmt = select(Question).where(Question.status == "active")
    if request.module:
        stmt = stmt.where(Question.module == request.module)
    if request.second_level:
        stmt = stmt.where(Question.second_level == request.second_level)
    if request.qid:
        stmt = stmt.where(Question.qid == request.qid)
    stmt = stmt.order_by(func.random()).limit(request.limit)
    questions = list(db.scalars(stmt))
    if not questions:
        from app.errors import NotFoundError

        raise NotFoundError("no questions match the requested filters")
    session = ExamSession(user_id=user_id, paper_id=None, status="in_progress", mode="practice")
    db.add(session)
    db.flush()
    _attach_questions(db, session, questions, "practice")
    db.flush()
    log_event(
        "INFO",
        "practice_started",
        db,
        user_id=user_id,
        session_id=session.id,
        questions=len(questions),
    )
    return session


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


def autosave_answer(
    db: Session, user_id: int, session_id: int, question_id: int, answer: Any
) -> dict[str, Any]:
    from app.errors import NotFoundError

    session = get_session(db, session_id, user_id)
    item = next((q for q in session.session_questions if q.question_id == question_id), None)
    if item is None:
        raise NotFoundError("question is not part of this session")
    question = db.get(Question, question_id)
    if question is None:
        raise NotFoundError("question not found")
    snapshot = item.answer_snapshot or _snapshot(_version_for(db, question), question)
    correct = grade_answer(answer, snapshot.get("answer") or question.answer)
    item.answer = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
    item.is_correct = correct
    item.answered_at = _now()

    existing = db.scalar(
        select(UserAnswer).where(
            UserAnswer.user_id == user_id,
            UserAnswer.session_id == session_id,
            UserAnswer.question_id == question_id,
        )
    )
    if existing is None:
        existing = UserAnswer(
            user_id=user_id,
            question_id=question_id,
            session_id=session_id,
            question_version_id=item.question_version_id,
            qid=question.qid,
        )
        db.add(existing)
    existing.answer = item.answer
    existing.answer_snapshot = snapshot
    existing.is_correct = correct
    db.add(
        StudyRecord(
            user_id=user_id,
            question_id=question_id,
            activity="practice_answer",
            answer=item.answer,
            is_correct=correct,
            created_at=_now(),
        )
    )
    db.flush()
    if not correct:
        # Wrong answers land in the wrong-question book automatically (spec: 错题本).
        from app.services.review_service import record_wrong

        record_wrong(db, user_id, question_id, reason="practice")
        db.flush()
    return {
        "session_id": session_id,
        "question_id": question_id,
        "answer": item.answer,
        "correct": correct,
        "correct_answer": snapshot.get("answer"),
        "explanation": snapshot.get("explanation"),
    }


def finish_practice(db: Session, user_id: int, session_id: int) -> ExamSession:
    session = get_session(db, session_id, user_id)
    if session.status != "finished":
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


def create_exam(db: Session, user_id: int, request: ExamGenerateRequest) -> ExamSession:
    from app.errors import BadRequestError

    stmt = select(PaperQuestion).options(selectinload(PaperQuestion.question))
    if request.paper_id is not None:
        stmt = stmt.where(PaperQuestion.paper_id == request.paper_id)
    if request.module:
        stmt = stmt.join(Question, PaperQuestion.question_id == Question.id).where(
            Question.module == request.module
        )
    occurrences = list(db.scalars(stmt))
    if not occurrences:
        raise BadRequestError("no questions available for the requested exam")
    random.Random(request.seed or 0).shuffle(occurrences)
    selected = occurrences[: request.question_count]
    paper_id = request.paper_id or selected[0].paper_id
    session = ExamSession(user_id=user_id, paper_id=paper_id, status="in_progress", mode="exam")
    db.add(session)
    db.flush()
    _attach_questions(db, session, [occ.question for occ in selected], "exam")
    db.flush()
    log_event(
        "INFO",
        "exam_created",
        db,
        user_id=user_id,
        session_id=session.id,
        paper_id=paper_id,
        questions=len(selected),
    )
    return session


def build_exam_report(db: Session, user_id: int, session_id: int) -> dict[str, Any]:
    session = get_session(db, session_id, user_id)
    # An exam report is also useful while the paper is in progress: unanswered
    # questions are simply shown as blank, and finishing finalises the score.
    # Keeping the GET side effect-free avoids surprising 400s for front-end
    # polling or deep links opened before the student presses "submit".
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
        snapshot = item.answer_snapshot or {}
        gold = snapshot.get("answer") or (item.question.answer if item.question else "")
        is_correct = bool(item.is_correct)
        answered += int(item.answer is not None)
        correct += int(is_correct)
        items.append(
            {
                "seq": item.seq,
                "question_id": item.question_id,
                "qid": item.question.qid if item.question else None,
                "stem": item.question.stem if item.question else None,
                "answer": item.answer,
                "correct_answer": gold,
                "is_correct": is_correct,
                "explanation": snapshot.get("explanation"),
                "answer_snapshot": snapshot,
            }
        )
    return {
        "session_id": session.id,
        "paper_id": session.paper_id,
        "total": len(answers),
        "answered": answered,
        "correct": correct,
        "accuracy": correct / len(answers) if answers else 0.0,
        "items": items,
    }
