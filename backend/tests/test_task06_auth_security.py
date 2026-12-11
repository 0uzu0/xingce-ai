"""Task-06: JWT enforcement, RBAC guards and cross-user isolation.

Audit item 14 (backend part): every personal-data route must reject
unauthenticated callers, students must be rejected on admin routes, and one
user must never read another user's sessions / wrong questions / favorites.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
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
from app.models import Question, User  # noqa: E402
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


def _register(client: TestClient, email: str) -> dict[str, Any]:
    response = client.post(
        f"{PREFIX}/auth/register",
        json={"email": email, "password": "secret123", "full_name": email},
    )
    assert response.status_code == 200, response.text
    login = client.post(
        f"{PREFIX}/auth/login", json={"email": email, "password": "secret123"}
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _seed_question(session, qid: str = "T06-SEC-1") -> Question:
    question = Question(
        qid=qid,
        stem="1+1=?",
        options_json={"A": "1", "B": "2"},
        answer="B",
        explanation="basic",
        module="常识判断",
        status="active",
    )
    session.add(question)
    session.flush()
    return question


def _admin_token(session) -> str:
    session.add(
        User(
            email="admin@example.com",
            hashed_password=hash_password("Passw0rd!"),
            full_name="Admin",
            role="admin",
            is_active=True,
        )
    )
    session.flush()
    token, _ = create_access_token(
        session.query(User.id).filter(User.email == "admin@example.com").scalar(), "admin"
    )
    return token


# --------------------------------------------------------------------------- #
# JWT 校验
# --------------------------------------------------------------------------- #
def test_missing_token_is_401_on_personal_routes(isolated_client):
    client, _ = isolated_client
    for path in ("/stats", "/favorites", "/wrong-questions", "/auth/me"):
        assert client.get(f"{PREFIX}{path}").status_code == 401, path
    assert client.post(f"{PREFIX}/practice/sessions", json={"limit": 1}).status_code == 401


def test_garbled_and_bad_subject_tokens_are_401(isolated_client):
    client, _ = isolated_client
    bad_headers = [
        {"Authorization": "Bearer not.a.jwt"},
        {"Authorization": "Bearer a.b.c"},
        {"Authorization": "Basic Zm9vOmJhcg=="},
    ]
    for headers in bad_headers:
        assert client.get(f"{PREFIX}/auth/me", headers=headers).status_code == 401


def test_token_for_deleted_or_inactive_user_is_401(isolated_client):
    client, session = isolated_client
    user = User(
        email="ghost@example.com",
        hashed_password=hash_password("secret123"),
        full_name="Ghost",
        role="student",
        is_active=True,
    )
    session.add(user)
    session.flush()
    token, _ = create_access_token(user.id, "student")
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get(f"{PREFIX}/auth/me", headers=headers).status_code == 200
    user.is_active = False
    session.commit()
    assert client.get(f"{PREFIX}/auth/me", headers=headers).status_code == 401
    # A numeric subject that does not exist must not authenticate either.
    token2, _ = create_access_token(999999, "student")
    assert (
        client.get(f"{PREFIX}/auth/me", headers={"Authorization": f"Bearer {token2}"}).status_code
        == 401
    )


def test_register_cannot_self_assign_admin_role(isolated_client):
    client, session = isolated_client
    response = client.post(
        f"{PREFIX}/auth/register",
        json={
            "email": "sneaky@example.com",
            "password": "secret123",
            "full_name": "Sneaky",
            "role": "admin",
        },
    )
    assert response.status_code == 400, response.text
    emails = [row.email for row in session.query(User).all()]
    assert "sneaky@example.com" not in emails


# --------------------------------------------------------------------------- #
# admin 权限
# --------------------------------------------------------------------------- #
ADMIN_ROUTES_GET = (
    "/admin/stats",
    "/admin/repos",
    "/admin/syncs",
    "/admin/distill",
    "/admin/settings",
    "/admin/sync/diff",
)
ADMIN_ROUTES_POST = (
    "/admin/distill/process",
    "/admin/distill/enqueue",
    "/admin/search/rebuild",
)


def test_student_is_403_on_admin_routes(isolated_client):
    client, _ = isolated_client
    headers = _register(client, "student@example.com")
    for path in ADMIN_ROUTES_GET:
        assert client.get(f"{PREFIX}{path}", headers=headers).status_code == 403, path
    for path in ADMIN_ROUTES_POST:
        assert client.post(f"{PREFIX}{path}", headers=headers, json={}).status_code == 403, path


def test_admin_token_reaches_admin_routes(isolated_client):
    client, session = isolated_client
    token = _admin_token(session)
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get(f"{PREFIX}/admin/stats", headers=headers).status_code == 200
    assert client.get(f"{PREFIX}/admin/distill", headers=headers).status_code == 200


# --------------------------------------------------------------------------- #
# 越权访问他人数据
# --------------------------------------------------------------------------- #
def test_user_cannot_read_another_users_practice_session(isolated_client):
    client, session = isolated_client
    owner_headers = _register(client, "owner@example.com")
    intruder_headers = _register(client, "intruder@example.com")
    question = _seed_question(session)
    created = client.post(
        f"{PREFIX}/practice/sessions", headers=owner_headers, json={"limit": 1}
    )
    assert created.status_code == 200, created.text
    session_id = created.json()["id"]
    assert (
        client.get(f"{PREFIX}/practice/sessions/{session_id}", headers=intruder_headers).status_code
        == 404
    )
    assert (
        client.post(
            f"{PREFIX}/practice/sessions/{session_id}/answers",
            headers=intruder_headers,
            json={"question_id": question.id, "answer": "B"},
        ).status_code
        in (403, 404)
    )


def test_wrong_questions_and_favorites_are_scoped_to_owner(isolated_client):
    client, session = isolated_client
    owner_headers = _register(client, "owner2@example.com")
    intruder_headers = _register(client, "intruder2@example.com")
    question = _seed_question(session, qid="T06-SEC-2")

    started = client.post(f"{PREFIX}/practice/sessions", headers=owner_headers, json={"limit": 1})
    session_id = started.json()["id"]
    client.post(
        f"{PREFIX}/practice/sessions/{session_id}/answers",
        headers=owner_headers,
        json={"question_id": question.id, "answer": "A"},  # wrong on purpose
    )
    client.post(f"{PREFIX}/practice/sessions/{session_id}/finish", headers=owner_headers)

    wrong = client.get(f"{PREFIX}/wrong-questions", headers=owner_headers).json()
    rows = wrong["items"] if isinstance(wrong, dict) else wrong
    assert [row["question_id"] for row in rows] == [question.id]
    intruder_wrong = client.get(f"{PREFIX}/wrong-questions", headers=intruder_headers).json()
    intruder_rows = intruder_wrong["items"] if isinstance(intruder_wrong, dict) else intruder_wrong
    assert intruder_rows == []

    client.post(f"{PREFIX}/favorites", headers=owner_headers, json={"question_id": question.id})
    favorites = client.get(f"{PREFIX}/favorites", headers=owner_headers).json()
    assert [row["question_id"] for row in favorites] == [question.id]
    assert client.get(f"{PREFIX}/favorites", headers=intruder_headers).json() == []
