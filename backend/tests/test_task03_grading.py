"""Grading behaviour tests for Task 03.

The tests are intentionally contract-first: they exercise the documented
practice/exam flow (session -> save answers -> submit), assert that a submitted
report is immutable, and assert that missing gold answers or missing scoring
rules never produce fabricated scores.
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ExamSession, ExamSessionQuestion, Question  # noqa: E402
from app.services.auth_service import create_access_token, hash_password  # noqa: E402


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("fastapi") is None,
    reason="backend dependencies unavailable",
)


@pytest.fixture()
def isolated_db(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestSession()
    app.dependency_overrides[get_db] = lambda: session
    import app.database as database_module
    import app.deps as deps_module

    monkeypatch.setattr(deps_module, "get_db", lambda: iter([session]))
    monkeypatch.setattr(database_module, "engine", engine)
    monkeypatch.setenv("XINGCE_RATE_LIMIT_ENABLED", "false")
    try:
        yield session
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


@pytest.fixture()
def client(isolated_db):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def db_session(isolated_db):
    return isolated_db


def _admin(db_session) -> str:
    from app.models import User

    email = "admin@example.com"
    admin = db_session.scalar(select(User).where(User.email == email))
    if admin is None:
        admin = User(
            email=email,
            hashed_password=hash_password("Passw0rd!"),
            full_name="Admin",
            role="admin",
            is_active=True,
        )
        db_session.add(admin)
        db_session.flush()
    token, _ = create_access_token(admin.id, "admin")
    return token


def _headers(db_session) -> dict[str, str]:
    return {"Authorization": f"Bearer {_admin(db_session)}"}


def _seed_questions(db_session, *, with_answers: bool = True):
    questions = [
        Question(
            qid="GRADE-001",
            stem="1 + 1 = ?",
            options_json={"A": "1", "B": "2", "C": "3", "D": "4"},
            answer="B" if with_answers else None,
            explanation="2",
            module="数量关系",
            status="active",
            question_type="single_choice",
        ),
        Question(
            qid="GRADE-002",
            stem="2 + 2 = ?",
            options_json={"A": "2", "B": "3", "C": "4", "D": "5"},
            answer="C" if with_answers else None,
            explanation="4",
            module="数量关系",
            status="active",
            question_type="single_choice",
        ),
    ]
    db_session.add_all(questions)
    db_session.flush()
    return questions


def _data(response):
    body = response.json()
    if isinstance(body, dict) and "data" in body and "request_id" in body:
        return body["data"]
    return body


def _question_map(session_id: int, db_session):
    items = db_session.scalars(
        select(ExamSessionQuestion).where(ExamSessionQuestion.session_id == session_id)
    ).all()
    return {item.question_id: item.id for item in items}


def _create_practice_session(client, db_session, *, with_answers: bool = True):
    questions = _seed_questions(db_session, with_answers=with_answers)
    response = client.post(
        "/api/v1/practice/sessions",
        headers=_headers(db_session),
        json={"module": None, "limit": len(questions)},
    )
    assert response.status_code == 200, response.text
    session_id = _data(response)["id"]
    question_ids = set(_question_map(session_id, db_session))
    assert question_ids, "seeded questions must be attached to the session"
    return session_id, question_ids, questions


def _save_answers(client, db_session, session_id, question_ids):
    headers = _headers(db_session)
    for question_id in sorted(question_ids):
        response = client.put(
            f"/api/v1/practice/sessions/{session_id}/answers",
            headers=headers,
            json={"question_id": question_id, "answer": "B", "time_spent_seconds": 3},
        )
        assert response.status_code == 200, response.text
        assert _data(response)["saved"] is True


def _submit(client, db_session, session_id):
    return client.post(
        f"/api/v1/practice/sessions/{session_id}/submit",
        headers=_headers(db_session),
    )


def test_practice_submit_is_idempotently_conflicted_and_report_immutable(client, db_session):
    session_id, question_ids, _ = _create_practice_session(client, db_session)
    _save_answers(client, db_session, session_id, question_ids)

    first = _submit(client, db_session, session_id)
    assert first.status_code == 200, first.text
    report = _data(first)
    assert report["total"] == len(question_ids)
    assert report["answered"] == len(question_ids)
    assert report["session_id"] == session_id

    # A second submission must be rejected rather than silently graded twice.
    second = _submit(client, db_session, session_id)
    assert second.status_code == 409, second.text

    report_after = _data(client.get(
        f"/api/v1/exams/{session_id}", headers=_headers(db_session)
    ))
    assert report_after == report, "submitted report must not change"


def test_submit_without_standard_answers_never_marks_correct(client, db_session):
    session_id, question_ids, _ = _create_practice_session(
        client, db_session, with_answers=False
    )
    _save_answers(client, db_session, session_id, question_ids)

    session = db_session.get(ExamSession, session_id)
    session.is_submitted = True
    db_session.flush()
    from app.services.practice_service import build_exam_report

    report = build_exam_report(db_session, session.user_id, session_id)
    assert report["correct"] == 0, report
    assert all(item["is_correct"] is False for item in report["items"]), report


def test_missing_scoring_rules_do_not_fabricate_score(client, db_session):
    session_id, question_ids, _ = _create_practice_session(client, db_session)
    _save_answers(client, db_session, session_id, question_ids)

    # A session without a paper cannot have paper_questions scoring rules.
    session = db_session.get(ExamSession, session_id)
    assert session.paper_id is None
    response = _submit(client, db_session, session_id)
    assert response.status_code == 200, response.text
    report = _data(response)
    assert "score" not in report or report["score"] is None, report
    score_json = report.get("score_json") or {}
    assert not score_json.get("score"), report


def test_exam_session_submit_flow_is_immutable(client, db_session):
    questions = _seed_questions(db_session)
    generation = client.post(
        "/api/v1/exams",
        headers=_headers(db_session),
        json={"title": "Task 03 mock", "question_count": 2, "seed": 7},
    )
    assert generation.status_code == 200, generation.text
    payload = _data(generation)
    session_id = payload.get("session_id") or payload.get("id")
    assert session_id

    # The exam retrieval contract is GET /exams/{id}, not /exams/{id}/report.
    fetched = client.get(f"/api/v1/exams/{session_id}", headers=_headers(db_session))
    assert fetched.status_code == 200, fetched.text
    before = _data(fetched)

    submitted = client.post(
        f"/api/v1/exams/{session_id}/submit", headers=_headers(db_session)
    )
    assert submitted.status_code == 200, submitted.text
    after = _data(submitted)
    assert after["session_id"] == session_id

    duplicate = client.post(
        f"/api/v1/exams/{session_id}/submit", headers=_headers(db_session)
    )
    assert duplicate.status_code == 409, duplicate.text

    final = _data(client.get(
        f"/api/v1/exams/{session_id}", headers=_headers(db_session)
    ))
    assert final == after
    assert before.get("status") != "submitted" or final == before
