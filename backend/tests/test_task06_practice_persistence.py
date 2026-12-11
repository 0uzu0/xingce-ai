"""Task-06: answer persistence, auto grading, duplicate-submit guard,
historical version snapshots, wrong-question history, material association
and statistics grounding (audit items 3/4/5/10 + coverage list)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("fastapi") is None,
    reason="backend dependencies unavailable",
)

from app.database import Base, get_db  # noqa: E402
from app.deps import get_session_factory  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    AnswerEvent,
    ExamSessionQuestion,
    Question,
    QuestionMaterial,
    QuestionVersion,
    StudyRecord,
    UserAnswer,
    WrongQuestion,
    WrongQuestionReview,
)
from app.services.auth_service import create_access_token, hash_password  # noqa: E402

PREFIX = "/api/v1"


@pytest.fixture()
def isolated_client(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestSession()
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[get_session_factory] = lambda: TestSession
    import app.database as database_module
    import app.deps as deps_module

    monkeypatch.setattr(deps_module, "get_db", lambda: iter([session]))
    monkeypatch.setattr(database_module, "engine", engine)
    monkeypatch.setenv("XINGCE_RATE_LIMIT_ENABLED", "false")
    try:
        with TestClient(app) as client:
            yield client, session
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


def _headers(client: TestClient) -> dict[str, str]:
    client.post(
        f"{PREFIX}/auth/register",
        json={"email": "learner@example.com", "password": "secret123", "full_name": "L"},
    )
    token = client.post(
        f"{PREFIX}/auth/login",
        json={"email": "learner@example.com", "password": "secret123"},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _seed(session, qid: str, answer: str = "B", point: str = "资料分析") -> Question:
    question = Question(
        qid=qid,
        stem=f"{qid} 题干",
        options_json={"A": "1", "B": "2", "C": "3", "D": "4"},
        answer=answer,
        explanation="解析",
        module="资料分析",
        status="active",
    )
    session.add(question)
    session.flush()
    return question


def _start_and_answer(
    client: TestClient, session, *, qid: str, answer: str, idempotency_key: str | None = None
) -> tuple[dict[str, Any], Question]:
    question = _seed(session, qid)
    started = client.post(f"{PREFIX}/practice/sessions", json={"limit": 1})
    assert started.status_code == 200, started.text
    session_id = started.json()["id"]
    # Sequential mode picks by id; answer whatever item the session attached.
    detail = client.get(f"{PREFIX}/practice/sessions/{session_id}")
    assert detail.status_code == 200, detail.text
    items = detail.json()["questions"]
    target_id = items[0]["question_id"]
    payload: dict[str, Any] = {"question_id": target_id, "answer": answer}
    if idempotency_key:
        payload["idempotency_key"] = idempotency_key
    answered = client.post(
        f"{PREFIX}/practice/sessions/{session_id}/answers",
        json=payload,
    )
    assert answered.status_code == 200, answered.text
    return {
        "id": session_id,
        "response": answered.json(),
        "question_id": target_id,
    }, question


# --------------------------------------------------------------------------- #
# 审计项 3: 答题真正写库
# --------------------------------------------------------------------------- #
def test_answer_persists_user_answer_answer_event_and_study_record(isolated_client):
    client, session = isolated_client
    headers = _headers(client)
    client.headers.update(headers)
    outcome, question = _start_and_answer(client, session, qid="T06-P-1", answer="B")

    user_answer = session.scalar(select(UserAnswer).order_by(UserAnswer.id.desc()))
    assert user_answer is not None
    assert user_answer.question_id == question.id
    assert user_answer.session_id == outcome["id"]
    assert user_answer.is_correct is True
    assert user_answer.qid == question.qid
    assert isinstance(user_answer.answer_snapshot, dict)

    events = session.scalars(
        select(AnswerEvent).where(AnswerEvent.question_id == question.id)
    ).all()
    assert len(events) >= 1, "answer must be recorded as an AnswerEvent"

    study = session.scalars(
        select(StudyRecord).where(StudyRecord.user_id == user_answer.user_id)
    ).all()
    assert any(record.activity == "practice_answer" for record in study), study


def test_idempotency_key_dedupes_repeated_autosave(isolated_client):
    client, session = isolated_client
    _headers(client)
    client.headers.update(
        {"Authorization": "Bearer " + client.post(
            f"{PREFIX}/auth/login",
            json={"email": "learner@example.com", "password": "secret123"},
        ).json()["access_token"]}
    )
    question = _seed(session, qid="T06-P-2")
    started = client.post(f"{PREFIX}/practice/sessions", json={"limit": 1})
    session_id = started.json()["id"]
    payload = {"question_id": question.id, "answer": "B", "idempotency_key": "key-123"}
    first = client.post(f"{PREFIX}/practice/sessions/{session_id}/answers", json=payload)
    second = client.post(f"{PREFIX}/practice/sessions/{session_id}/answers", json=payload)
    assert first.status_code == 200 and second.status_code == 200
    user_answers = session.scalars(select(UserAnswer).where(UserAnswer.question_id == question.id)).all()
    assert len(user_answers) == 1, "same idempotency key must not duplicate UserAnswer rows"
    assert second.json().get("idempotent") is True or second.json().get("saved") is True


# --------------------------------------------------------------------------- #
# 审计项 5: 错题完整历史
# --------------------------------------------------------------------------- #
def test_wrong_answer_creates_wrong_question_and_review_history(isolated_client):
    client, session = isolated_client
    _headers(client)
    client.headers.update(
        {"Authorization": "Bearer " + client.post(
            f"{PREFIX}/auth/login",
            json={"email": "learner@example.com", "password": "secret123"},
        ).json()["access_token"]}
    )
    question = _seed(session, qid="T06-P-3")
    wrongs: list[int] = []
    for _ in range(2):  # answer the same question wrong in two sessions
        started = client.post(f"{PREFIX}/practice/sessions", json={"limit": 1})
        session_id = started.json()["id"]
        answered = client.post(
            f"{PREFIX}/practice/sessions/{session_id}/answers",
            json={"question_id": question.id, "answer": "A"},
        )
        assert answered.status_code == 200, answered.text
        client.post(f"{PREFIX}/practice/sessions/{session_id}/finish")

    wrong = session.scalar(select(WrongQuestion).where(WrongQuestion.question_id == question.id))
    assert wrong is not None
    session.refresh(wrong)
    assert wrong.wrong_count == 2, "repeated wrong answers must increment wrong_count"
    rows = session.scalars(
        select(WrongQuestion).where(WrongQuestion.question_id == question.id)
    ).all()
    assert len(rows) == 1, "no duplicate WrongQuestion rows"

    # manual review entries accumulate as full history
    listed = client.get(f"{PREFIX}/wrong-questions").json()
    items = listed["items"] if isinstance(listed, dict) else listed
    wrong_id = items[0]["id"]
    client.post(f"{PREFIX}/wrong-questions/{wrong_id}/review", json={"result": "mastered"})
    client.post(f"{PREFIX}/wrong-questions/{wrong_id}/review", json={"result": "again"})
    reviews = session.scalars(
        select(WrongQuestionReview).where(WrongQuestionReview.wrong_question_id == wrong_id)
    ).all()
    assert len(reviews) == 2, "both review rounds must be kept"


# --------------------------------------------------------------------------- #
# 重复交卷: 幂等或拒绝
# --------------------------------------------------------------------------- #
def test_double_submit_with_same_token_is_idempotent(isolated_client):
    client, session = isolated_client
    _headers(client)
    client.headers.update(
        {"Authorization": "Bearer " + client.post(
            f"{PREFIX}/auth/login",
            json={"email": "learner@example.com", "password": "secret123"},
        ).json()["access_token"]}
    )
    outcome, _ = _start_and_answer(client, session, qid="T06-P-4", answer="B")
    session_id = outcome["id"]
    first = client.post(f"{PREFIX}/practice/sessions/{session_id}/finish")
    assert first.status_code == 200, first.text
    token = first.json().get("finish_token")
    assert token
    retry = client.post(
        f"{PREFIX}/practice/sessions/{session_id}/finish",
        json={"finish_token": token},
    )
    assert retry.status_code == 200, retry.text
    body = retry.json()
    assert body.get("duplicate") is True or body.get("finish_token") == token


def test_double_submit_with_conflicting_token_is_rejected(isolated_client):
    client, session = isolated_client
    _headers(client)
    client.headers.update(
        {"Authorization": "Bearer " + client.post(
            f"{PREFIX}/auth/login",
            json={"email": "learner@example.com", "password": "secret123"},
        ).json()["access_token"]}
    )
    outcome, _ = _start_and_answer(client, session, qid="T06-P-5", answer="B")
    session_id = outcome["id"]
    first = client.post(f"{PREFIX}/practice/sessions/{session_id}/finish")
    token = first.json()["finish_token"]
    conflict = client.post(
        f"{PREFIX}/practice/sessions/{session_id}/finish",
        json={"finish_token": "different-token"},
    )
    assert conflict.status_code == 409, conflict.text


def test_second_unauthenticated_submit_does_not_duplicate_report(isolated_client):
    client, session = isolated_client
    _headers(client)
    client.headers.update(
        {"Authorization": "Bearer " + client.post(
            f"{PREFIX}/auth/login",
            json={"email": "learner@example.com", "password": "secret123"},
        ).json()["access_token"]}
    )
    outcome, _ = _start_and_answer(client, session, qid="T06-P-6", answer="B")
    session_id = outcome["id"]
    first = client.post(f"{PREFIX}/practice/sessions/{session_id}/finish")
    assert first.status_code == 200
    second = client.post(f"{PREFIX}/practice/sessions/{session_id}/finish")
    # Second plain submit must not rebuild a different report: same score.
    if second.status_code == 200:
        assert second.json().get("correct") == first.json().get("correct")
        assert second.json().get("finish_token") == first.json().get("finish_token")
    else:
        assert second.status_code == 409


# --------------------------------------------------------------------------- #
# 审计项 4: 历史版本保留 + 审计项 10: 归档后历史仍可解析
# --------------------------------------------------------------------------- #
def test_session_stores_question_version_and_snapshot(isolated_client):
    client, session = isolated_client
    _headers(client)
    client.headers.update(
        {"Authorization": "Bearer " + client.post(
            f"{PREFIX}/auth/login",
            json={"email": "learner@example.com", "password": "secret123"},
        ).json()["access_token"]}
    )
    question = _seed(session, qid="T06-P-7")
    version = QuestionVersion(
        question_id=question.id,
        qid=question.qid,
        version_no=1,
        content_json={"stem": question.stem, "options": question.options_json},
        answer_snapshot={"answer": question.answer},
        explanation_snapshot=question.explanation,
    )
    session.add(version)
    session.flush()

    started = client.post(f"{PREFIX}/practice/sessions", json={"limit": 1})
    session_id = started.json()["id"]
    item = session.scalar(
        select(ExamSessionQuestion).where(ExamSessionQuestion.session_id == session_id)
    )
    assert item.question_version_id == version.id, "session must pin the version id"
    assert item.answer_snapshot["question_version_id"] == version.id
    assert item.answer_snapshot["content"]["stem"] == question.stem


def test_archived_question_keeps_history_resolvable(isolated_client):
    client, session = isolated_client
    _headers(client)
    client.headers.update(
        {"Authorization": "Bearer " + client.post(
            f"{PREFIX}/auth/login",
            json={"email": "learner@example.com", "password": "secret123"},
        ).json()["access_token"]}
    )
    outcome, question = _start_and_answer(client, session, qid="T06-P-8", answer="A")
    session_id = outcome["id"]
    client.post(f"{PREFIX}/practice/sessions/{session_id}/finish")

    # Archive the question as an import/sync update would.
    question.status = "archived"
    session.commit()

    detail = client.get(f"{PREFIX}/practice/sessions/{session_id}")
    assert detail.status_code == 200, detail.text
    items = detail.json()["questions"]
    assert items[0]["question_id"] == question.id
    assert items[0]["qid"] == question.qid, "archived session still resolves the question"

    user_answer = session.scalar(select(UserAnswer).where(UserAnswer.question_id == question.id))
    assert user_answer is not None, "archiving must not delete user answers"
    wrong = session.scalar(select(WrongQuestion).where(WrongQuestion.question_id == question.id))
    assert wrong is not None, "archiving must not delete wrong questions"


# --------------------------------------------------------------------------- #
# 材料关联 + 统计数据
# --------------------------------------------------------------------------- #
def test_question_material_is_linked_and_returned(isolated_client):
    client, session = isolated_client
    _headers(client)
    client.headers.update(
        {"Authorization": "Bearer " + client.post(
            f"{PREFIX}/auth/login",
            json={"email": "learner@example.com", "password": "secret123"},
        ).json()["access_token"]}
    )
    question = _seed(session, qid="T06-P-9")
    session.add(
        QuestionMaterial(
            question_id=question.id,
            qid=question.qid,
            material_key="default",
            content="2023年全国粮食产量69541万吨，比上年增长1.3%。",
        )
    )
    session.commit()
    detail = client.get(f"{PREFIX}/questions/{question.id}")
    assert detail.status_code == 200, detail.text
    assert "69541" in (detail.json().get("material") or ""), detail.json()


def test_stats_reflect_answered_history(isolated_client):
    client, session = isolated_client
    _headers(client)
    client.headers.update(
        {"Authorization": "Bearer " + client.post(
            f"{PREFIX}/auth/login",
            json={"email": "learner@example.com", "password": "secret123"},
        ).json()["access_token"]}
    )
    _start_and_answer(client, session, qid="T06-P-10", answer="B")
    outcome_wrong, _ = _start_and_answer(client, session, qid="T06-P-11", answer="A")
    client.post(f"{PREFIX}/practice/sessions/{outcome_wrong['id']}/finish")

    stats = client.get(f"{PREFIX}/stats")
    assert stats.status_code == 200, stats.text
    body = stats.json()
    assert body["answered"] >= 2
    assert body["correct"] >= 1
    assert body["open_wrong_questions"] >= 1
