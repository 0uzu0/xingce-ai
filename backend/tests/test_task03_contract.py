"""Contract tests for Task 03: full v1 route surface and API conventions.

These tests describe the required contract, not merely the current
implementation: several assertions are expected to fail until the security,
envelope, pagination and full routing work is merged.
"""
from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("fastapi") is None,
    reason="backend dependencies unavailable",
)


# method, normalized OpenAPI path (must match the task specification exactly)
SPEC_ROUTES = [
    ("post", "/api/v1/auth/refresh"),
    ("post", "/api/v1/auth/logout"),
    ("get", "/api/v1/questions/{id}"),
    ("get", "/api/v1/papers"),
    ("get", "/api/v1/subjects"),
    ("put", "/api/v1/practice/sessions/{id}/answers"),
    ("post", "/api/v1/practice/sessions/{id}/submit"),
    ("post", "/api/v1/exams"),
    ("get", "/api/v1/exams/{id}"),
    ("post", "/api/v1/exams/{id}/submit"),
    ("get", "/api/v1/wrong-questions"),
    ("post", "/api/v1/wrong-questions/{id}/review"),
    ("get", "/api/v1/knowledge/points"),
    ("get", "/api/v1/knowledge/cards"),
    ("get", "/api/v1/knowledge/cards/{id}"),
    ("get", "/api/v1/knowledge/relations"),
    ("post", "/api/v1/ai/explain"),
    ("post", "/api/v1/ai/chat"),
    ("get", "/api/v1/statistics/overview"),
    ("get", "/api/v1/statistics/daily"),
    ("get", "/api/v1/statistics/subjects"),
    ("get", "/api/v1/statistics/weak-points"),
    ("post", "/api/v1/admin/sync"),
    ("get", "/api/v1/admin/sync/history"),
    ("get", "/api/v1/admin/distill/tasks"),
    ("post", "/api/v1/admin/distill/tasks"),
]

# Shared shape of successful paginated responses; the first path is the one
# used by the documented wrong-questions endpoint.
PAGINATED_PATHS = [
    "/api/v1/wrong-questions",
    "/api/v1/questions",
    "/api/v1/papers",
]


@pytest.fixture()
def isolated_client(monkeypatch):
    """TestClient with a clean SQLite database, matching test_backend.py."""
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
    # The middleware reads the module-level `settings` object captured at
    # import time, so set both the environment and that object.  Otherwise
    # setting only os.environ here would be invisible to the existing app.
    monkeypatch.setenv("XINGCE_ENVELOPE_ENABLED", "true")
    import app.config as config_module

    # `Settings` is frozen; write the already-imported singleton directly so
    # the middleware observes the same toggle that the environment describes.
    object.__setattr__(config_module.settings, "rate_limit_enabled", False)
    object.__setattr__(config_module.settings, "envelope_enabled", True)
    try:
        with TestClient(app) as client:
            yield client, session
    finally:
        object.__setattr__(config_module.settings, "rate_limit_enabled", True)
        object.__setattr__(config_module.settings, "envelope_enabled", False)
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


def _payload(response, *, success: bool):
    body = response.json()
    assert isinstance(body, dict), body
    # The response-envelope layer exposes the numeric wire code in `code`
    # (`error_code` can also be present). Legacy access tokens and the
    # intentionally passthrough health route keep their native shape.
    wire_code = body.get("code", body.get("error_code"))
    if success:
        assert wire_code == 0, body
        assert body.get("message") == "success", body
        assert "data" in body, body
    else:
        assert wire_code != 0, body
        assert isinstance(body.get("message"), str) and body["message"], body
    rid = body.get("request_id") or response.headers.get("X-Request-ID")
    assert isinstance(rid, str) and rid, body
    body["request_id"] = rid
    return body


def _token(client, email="contract-student@example.com", role="student"):
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "secret123", "full_name": "Student", "role": role},
    )
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "secret123"}
    )
    assert response.status_code == 200, response.text
    return _payload(response, success=True)["data"]["access_token"]


def _student_headers(client) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(client)}"}


def _register_admin(client, session, email="contract-admin@example.com"):
    from app.services.auth_service import ensure_admin

    user = ensure_admin(session, email, "AdminPassw0rd!")
    assert user is not None
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "AdminPassw0rd!"}
    )
    assert response.status_code == 200, response.text
    return _payload(response, success=True)["data"]["access_token"]


def test_openapi_contains_all_spec_routes(isolated_client):
    client, _ = isolated_client
    spec = client.get("/openapi.json").json()
    paths = spec["paths"]
    missing = []
    for method, path in SPEC_ROUTES:
        if path not in paths or method not in paths[path]:
            missing.append(f"{method.upper()} {path}")
    assert not missing, "Missing Task 03 routes in OpenAPI: " + ", ".join(missing)


def test_success_and_error_envelopes(isolated_client):
    client, _ = isolated_client
    ok = client.get("/api/v1/wrong-questions", headers=_student_headers(client))
    assert ok.status_code == 200, ok.text
    _payload(ok, success=True)

    bad = client.post(
        "/api/v1/auth/login", json={"email": "none@example.com", "password": "secret123"}
    )
    assert bad.status_code in (400, 401), bad.text
    _payload(bad, success=False)


def test_envelope_opt_in_uses_env_flag(isolated_client, monkeypatch):
    import app.config as config_module

    client, _ = isolated_client
    headers = _student_headers(client)
    monkeypatch.setenv("XINGCE_ENVELOPE_ENABLED", "true")
    object.__setattr__(config_module.settings, "envelope_enabled", True)
    success = _payload(client.get("/api/v1/wrong-questions", headers=headers), success=True)
    assert success["code"] == 0

    monkeypatch.setenv("XINGCE_ENVELOPE_ENABLED", "false")
    object.__setattr__(config_module.settings, "envelope_enabled", False)
    legacy = client.get("/api/v1/wrong-questions", headers=headers).json()
    assert "data" not in legacy
    assert "code" not in legacy
    assert "request_id" not in legacy


def test_request_id_is_echoed_and_stable(isolated_client):
    client, _ = isolated_client
    rid = "task03-contract-request-id"
    response = client.get(
        "/api/v1/wrong-questions",
        headers={**_student_headers(client), "X-Request-ID": rid},
    )
    assert response.headers.get("X-Request-ID") == rid
    assert _payload(response, success=True)["request_id"] == rid


@pytest.mark.parametrize("path", PAGINATED_PATHS)
def test_paginated_schema(isolated_client, path):
    client, _ = isolated_client
    headers = _student_headers(client)
    response = client.get(path, headers=headers)
    assert response.status_code == 200, response.text
    data = _payload(response, success=True)["data"]
    assert isinstance(data, dict), data
    # Page metadata may still be evolving in the backend; these assertions
    # document the full target contract.
    for key in ("items", "total", "page", "page_size"):
        assert key in data, f"{path} pagination is missing {key}: {data}"


def test_unauthenticated_admin_endpoints_return_401(isolated_client):
    client, _ = isolated_client
    for path in ("/api/v1/admin/sync/history", "/api/v1/admin/distill/tasks"):
        response = client.get(path)
        assert response.status_code == 401, (path, response.text)
        _payload(response, success=False)


def test_student_access_to_admin_endpoints_returns_403(isolated_client):
    client, _ = isolated_client
    token = _token(client)
    headers = {"Authorization": f"Bearer {token}"}
    for path in ("/api/v1/admin/sync/history", "/api/v1/admin/distill/tasks"):
        response = client.get(path, headers=headers)
        assert response.status_code == 403, (path, response.text)
        _payload(response, success=False)


def test_refresh_rotates_access_token_and_logout_revokes_refresh(isolated_client):
    client, _ = isolated_client
    _token(client)
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "contract-student@example.com", "password": "secret123"},
    )
    tokens = _payload(login, success=True)["data"]
    refresh_token = tokens["refresh_token"]

    refreshed = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": refresh_token}
    )
    assert refreshed.status_code == 200, refreshed.text
    new_tokens = _payload(refreshed, success=True)["data"]
    assert new_tokens["access_token"]
    assert new_tokens["token_type"] == "bearer"

    headers = {"Authorization": f"Bearer {new_tokens['access_token']}"}
    logged_out = client.post("/api/v1/auth/logout", headers=headers)
    assert logged_out.status_code in (200, 204), logged_out.text

    after_logout = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": refresh_token}
    )
    assert after_logout.status_code == 401, after_logout.text
    _payload(after_logout, success=False)


def test_login_rate_limit_returns_429(isolated_client, monkeypatch):
    client, _ = isolated_client
    monkeypatch.setenv("XINGCE_RATE_LIMIT_ENABLED", "true")
    # The limiter is a process-wide fixed window; avoid a stale counter from a
    # prior test in the same process by using an unpredictable source address.
    import uuid

    headers = {"X-Forwarded-For": f"192.0.2.{uuid.uuid4().int % 200 + 1}"}
    statuses = []
    for _ in range(12):
        response = client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@example.com", "password": "secret123"},
            headers=headers,
        )
        statuses.append(response.status_code)
    assert 429 in statuses, f"Expected login throttling after repeated attempts: {statuses}"


def test_log_event_masks_secrets(isolated_client):
    client, session = isolated_client
    from app.observability import log_event

    password = "S3cr3t-Password!"
    api_key = "sk-task03-should-never-appear"
    log_event("INFO", "task03-secret-test", session, password=password, api_key=api_key)

    from app.models import SystemLog

    rows = session.query(SystemLog).filter(SystemLog.message == "task03-secret-test").all()
    assert rows, "log_event(db=...) must persist a SystemLog row"
    serialized = json.dumps([row.context_json for row in rows], ensure_ascii=False)
    assert password not in serialized, serialized
    assert api_key not in serialized, serialized


def test_admin_can_reach_spec_admin_routes(isolated_client):
    client, session = isolated_client
    token = _register_admin(client, session)
    headers = {"Authorization": f"Bearer {token}"}
    for path in ("/api/v1/admin/sync/history", "/api/v1/admin/distill/tasks"):
        response = client.get(path, headers=headers)
        assert response.status_code == 200, (path, response.text)
        _payload(response, success=True)
