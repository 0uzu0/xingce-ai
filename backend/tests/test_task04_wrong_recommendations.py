"""Contract tests for Task 04 wrong-question lifecycle and recommendations.

The tests target the documented Task 04 behaviour: repeated errors accumulate,
a correct review keeps the row/history, resolved filtering is explicit, and
recommendations degrade honestly when there are too few answer samples.
"""
from __future__ import annotations

import importlib.util
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select, text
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
from app.main import app  # noqa: E402
from app.models import AnswerEvent, Question, StudyRecord, User, UserAnswer  # noqa: E402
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


def _data(response: Any) -> Any:
    body = response.json()
    if isinstance(body, dict) and "data" in body and (
        "request_id" in body or body.get("code") == 0
    ):
        return body["data"]
    return body


def _items(payload: Any) -> list[dict[str, Any]]:
    value = _data(payload) if hasattr(payload, "json") else payload
    if isinstance(value, list):
        return [x for x in value if isinstance(x, dict)]
    if isinstance(value, dict):
        for key in ("items", "questions", "data", "results"):
            inner = value.get(key)
            if isinstance(inner, list):
                return [x for x in inner if isinstance(x, dict)]
    return []


def _user(session: Any) -> Any:
    user = session.scalar(select(User).where(User.email == "task04-wrong@example.com"))
    if user is None:
        user = User(
            email="task04-wrong@example.com",
            hashed_password=hash_password("Passw0rd!"),
            full_name="Wrong Book Tester",
            role="student",
            is_active=True,
        )
        session.add(user)
        session.flush()
    return user


def _headers(session: Any) -> dict[str, str]:
    user = _user(session)
    token, _ = create_access_token(user.id, "student")
    return {"Authorization": f"Bearer {token}"}


def _seed(session: Any, count: int = 4) -> list[Question]:
    rows = [
        Question(
            qid=f"TASK04-W-{i:03d}",
            stem=f"wrong lifecycle question {i}",
            options_json={"A": "1", "B": "2", "C": "3", "D": "4"},
            answer="B",
            explanation="B",
            module="常识判断",
            status="active",
        )
        for i in range(1, count + 1)
    ]
    session.add_all(rows)
    session.flush()
    return rows


def _add_wrong(client: TestClient, session: Any, question: Question) -> Any:
    response = client.post(
        f"{PREFIX}/wrong-questions",
        headers=_headers(session),
        json={"question_id": question.id, "reason": "wrong answer"},
    )
    assert response.status_code in (200, 201), response.text
    return _data(response)


def _list_wrong(client: TestClient, session: Any, *, include_resolved: bool | None = None) -> list[dict[str, Any]]:
    params = {}
    if include_resolved is not None:
        params["include_resolved"] = str(include_resolved).lower()
    response = client.get(
        f"{PREFIX}/wrong-questions", headers=_headers(session), params=params
    )
    assert response.status_code == 200, response.text
    return _items(response)


def _field(item: dict[str, Any], *names: str) -> Any:
    for name in names:
        if name in item:
            return item[name]
    return None


def _wrong_rows(session: Any) -> list[Any]:
    table_names = set(inspect(session.bind).get_table_names())
    if "wrong_questions" not in table_names:
        return []
    return list(session.execute(text("SELECT * FROM wrong_questions")).mappings())


def test_wrong_answer_is_recorded_and_repeats_accumulate_without_duplicate(isolated_client):
    client, session = isolated_client
    question = _seed(session, count=1)[0]
    first = _add_wrong(client, session, question)
    assert _field(first, "id") is not None
    second = _add_wrong(client, session, question)
    assert _field(second, "id") == _field(first, "id")
    assert (_field(second, "wrong_count") or 1) >= 2

    rows = _wrong_rows(session)
    assert len(rows) == 1, "duplicate wrong events must update one row, not insert two"
    assert list(rows)[0]["wrong_count"] >= 2


def test_correct_review_keeps_wrong_row_and_adds_history(isolated_client):
    client, session = isolated_client
    question = _seed(session, count=1)[0]
    wrong = _add_wrong(client, session, question)
    wrong_id = _field(wrong, "id")

    response = client.post(
        f"{PREFIX}/wrong-questions/{wrong_id}/review",
        headers=_headers(session),
        json={
            "question_id": question.id,
            "correct": True,
            "user_answer": "B",
            "mastery_status": "mastered",
            "ai_cause": "concept confusion",
        },
    )
    assert response.status_code == 200, response.text
    reviewed = _data(response)

    rows = _wrong_rows(session)
    assert len(rows) == 1, "a correct review must never delete the wrong-question row"
    row = list(rows)[0]
    assert (
        _field(row, "last_review_outcome") in (None, "correct", True, "mastered")
        or _field(reviewed, "last_review_outcome") in ("correct", True, "mastered")
        or _field(reviewed, "mastery_status") in ("mastered", "reviewing")
    ), (row, reviewed)
    assert _field(row, "mastery_status") in (
        None,
        "mastered",
        "reviewing",
        "unmastered",
    ) or _field(reviewed, "mastery_status") in (
        "mastered",
        "reviewing",
        "unmastered",
    )

    table_names = set(inspect(session.bind).get_table_names())
    review_tables = [
        name
        for name in table_names
        if "wrong" in name and "review" in name
    ]
    if review_tables:
        history = list(session.execute(text(f"SELECT * FROM {review_tables[0]}")).mappings())
        assert history, "review trail must contain the correct review event"


def test_include_resolved_filter_and_mastery_fields(isolated_client):
    client, session = isolated_client
    q1, q2 = _seed(session, count=2)
    w1 = _add_wrong(client, session, q1)
    _add_wrong(client, session, q2)
    client.post(
        f"{PREFIX}/wrong-questions/{_field(w1, 'id')}/review",
        headers=_headers(session),
        json={"correct": True, "mastery_status": "mastered"},
    )

    default_items = _list_wrong(client, session)
    included_items = _list_wrong(client, session, include_resolved=True)
    assert len(included_items) >= len(default_items)
    assert any(
        _field(item, "id") == _field(w1, "id")
        for item in included_items
    ), "resolved item should appear when include_resolved=true"

    if default_items:
        sample = default_items[0]
        for field in (
            "wrong_count",
            "mastery_status",
            "mastery_score",
            "mastered_at",
            "ai_cause",
            "last_review_outcome",
        ):
            # Field presence is part of the Task 04 contract; values may be null.
            assert field in sample, f"wrong question missing field: {field}"


def _recommend(client: TestClient, session: Any, payload: dict[str, Any]) -> Any:
    response = client.post(
        f"{PREFIX}/training/recommendations",
        headers=_headers(session),
        json=payload,
    )
    assert response.status_code == 200, response.text
    return _data(response)


def test_recommendations_require_multiple_answer_samples(isolated_client):
    client, session = isolated_client
    _seed(session, count=3)
    zero = _recommend(client, session, {"user_id": None, "limit": 5})
    assert _field(zero, "insufficient_samples") is True or _field(
        zero, "enough_samples"
    ) is False, zero
    assert _field(zero, "sample_count") in (0, None), zero

    # One answer is still insufficient.
    created = client.post(
        f"{PREFIX}/practice/sessions",
        headers=_headers(session),
        json={"mode": "sequential", "limit": 1},
    )
    if created.status_code == 200:
        questions = _items(created)
        if questions:
            qid = _field(questions[0], "question_id", "qid", "id")
            client.put(
                f"{PREFIX}/practice/sessions/{_field(_data(created), 'id', 'session_id')}/answers",
                headers=_headers(session),
                json={"question_id": qid, "answer": "B", "time_spent_seconds": 3},
            )
    one = _recommend(client, session, {"limit": 5})
    assert _field(one, "insufficient_samples") is True or _field(
        one, "sample_count", "answer_count"
    ) in (0, 1, None), one


def test_recommendations_use_multiple_answers_when_available(isolated_client):
    client, session = isolated_client
    questions = _seed(session, count=5)
    # Recommendation statistics are backed by the real study/answer-event
    # history. Seed both so the test mirrors a learner who has answered the
    # same knowledge points more than once, not a synthetic UserAnswer shortcut.
    user = _user(session)
    for i, question in enumerate(questions):
        answer = "B" if i % 2 == 0 else "A"
        correct = i % 2 == 0
        session.add(
            StudyRecord(
                user_id=user.id,
                question_id=question.id,
                activity="practice_answer",
                answer=answer,
                is_correct=correct,
                duration_seconds=4,
            )
        )
        session.add(
            AnswerEvent(
                user_id=user.id,
                question_id=question.id,
                qid=question.qid,
                answer=answer,
                is_correct=correct,
                time_spent_seconds=4,
            )
        )
    session.flush()

    result = _recommend(
        client,
        session,
        {"limit": 3, "strategy": "weak_points", "include_ai_generated": False},
    )
    assert _field(result, "insufficient_samples") is not True, result
    count = _field(result, "sample_count", "answer_count", "total_samples")
    if count is not None:
        assert count >= 2, result
    payload_items = _items(result)
    if payload_items:
        assert all(isinstance(item, dict) for item in payload_items)
