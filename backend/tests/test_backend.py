"""Tests for auth, parser/corpus, importer consistency and API smoke flows."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("jose") is None and importlib.util.find_spec("fastapi") is None,
    reason="backend dependencies unavailable",
)

from app.config import settings  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Question, User  # noqa: E402
from app.services.auth_service import create_access_token, hash_password, verify_password  # noqa: E402
from app.services.importer import consistency_check, import_corpus  # noqa: E402


@pytest.fixture()
def isolated_db(monkeypatch):
    """Give app-owned DB dependencies a clean in-memory DB for TestClient."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestSession()
    app.dependency_overrides[get_db] = lambda: session
    from app.deps import get_session_factory

    app.dependency_overrides[get_session_factory] = lambda: TestSession
    import app.database as database_module
    import app.deps as deps_module
    monkeypatch.setattr(deps_module, "get_db", lambda: iter([session]))
    monkeypatch.setattr(database_module, "engine", engine)
    try:
        yield session
    finally:
        app.dependency_overrides.clear()
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def client(isolated_db):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with TestingSession() as session:
        yield session
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def _admin(db_session) -> str:
    db_session.add(
        User(
            email="admin@example.com",
            hashed_password=hash_password("Passw0rd!"),
            full_name="Admin",
            role="admin",
            is_active=True,
        )
    )
    db_session.flush()
    # current_user() looks users up by the token's numeric subject.
    token, _ = create_access_token(
        db_session.scalar(select(User.id).where(User.email == "admin@example.com")), "admin"
    )
    return token


def test_password_hash_and_jwt_roundtrip():
    encoded = hash_password("correct horse battery staple")
    assert verify_password("correct horse battery staple", encoded)
    assert not verify_password("wrong", encoded)
    token, ttl = create_access_token(1, "student")
    assert ttl > 0 and token.count(".") == 2


def test_auth_register_login_me(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "student@example.com", "password": "secret123", "full_name": "Student"},
    )
    assert response.status_code == 200, response.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "student@example.com", "password": "secret123"},
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "student@example.com"


def test_login_wrong_password_is_401(client):
    client.post(
        "/api/v1/auth/register",
        json={"email": "wrongpw@example.com", "password": "secret123"},
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "wrongpw@example.com", "password": "not-the-password"},
    )
    assert login.status_code == 401, login.text
    assert login.json()["code"] == "unauthorized"


def test_real_corpus_import_and_idempotence(db_session):
    source = Path(settings.source_path)
    if not source.is_dir():
        pytest.skip("real source corpus not available")
    first = import_corpus(source, db=db_session)
    assert first["added"] > 0, first
    state = consistency_check(db_session)
    assert state["ok"] is True, state
    assert state["questions"] >= 3000, state
    second = import_corpus(source, db=db_session)
    assert second["added"] == 0, second
    assert second["modified"] == 0, second


def test_question_list_search_and_practice_flow(client, isolated_db):
    db_session = isolated_db
    token = _admin(db_session)
    headers = {"Authorization": f"Bearer {token}"}
    source = Path(settings.source_path)
    if source.is_dir():
        import_corpus(source, db=db_session)
    if db_session.scalar(select(func.count()).select_from(Question)) == 0:
        db_session.add(
            Question(
                qid="TEST-001",
                stem="1+1=?",
                options_json={"A": "1", "B": "2"},
                answer="B",
                explanation="basic arithmetic",
                module="常识判断",
                status="active",
            )
        )
        db_session.flush()
    listing = client.get("/api/v1/questions", headers=headers)
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] > 0
    search = client.get("/api/v1/search?q=%E5%88%A4%E6%96%AD", headers=headers)
    assert search.status_code == 200, search.text
    session = client.post(
        "/api/v1/practice/sessions",
        headers=headers,
        json={"module": None, "limit": 3},
    )
    assert session.status_code == 200, session.text
    session_id = session.json()["id"]
    question_id = session.json()["questions"][0]["question_id"]
    saved = client.post(
        f"/api/v1/practice/sessions/{session_id}/answers",
        headers=headers,
        json={"question_id": question_id, "answer": "B"},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["saved"] is True
    report = client.post(f"/api/v1/practice/sessions/{session_id}/finish", headers=headers)
    assert report.status_code == 200, report.text


def test_register_rejects_self_service_admin(client):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "sneaky@example.com",
            "password": "secret123",
            "full_name": "Sneaky",
            "role": "admin",
        },
    )
    assert response.status_code == 400, response.text


def test_ensure_admin_is_idempotent(db_session):
    from app.services.auth_service import ensure_admin, verify_password

    first = ensure_admin(db_session, "Root@Example.com", "Passw0rd!")
    assert first is not None and first.role == "admin" and first.email == "root@example.com"

    # A second boot must not duplicate the account nor reset a changed password.
    second = ensure_admin(db_session, "root@example.com", "AnotherPassw0rd!")
    assert second.id == first.id
    assert verify_password("Passw0rd!", second.hashed_password)
    assert db_session.scalar(select(func.count()).select_from(User)) == 1
