"""Admin console API coverage: model configs, prompt versions, logs, settings."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from test_backend import _admin, client, db_session, isolated_db  # noqa: F401  (pytest fixtures)

from app.models import DistillTask, Question, SystemLog
from app.services import admin_config_service


def _headers(db):
    return {"Authorization": f"Bearer {_admin(db)}"}


def _seed_question(db, qid="ADMIN-001"):
    question = Question(
        qid=qid,
        stem="下列关于行政法效力的说法正确的是？",
        options_json={"A": "甲", "B": "乙", "C": "丙", "D": "丁"},
        answer="A",
        explanation="解析：选 A。",
        module="判断推理",
        status="active",
    )
    db.add(question)
    db.flush()
    return question


# --------------------------------------------------------------------------- #
# A. model configs
# --------------------------------------------------------------------------- #
def test_model_crud_and_masked_echo(client, isolated_db, monkeypatch):  # noqa: F811
    headers = _headers(isolated_db)
    monkeypatch.setenv("XINGCE_AI_API_KEY", "sk-abcd1234efgh5678")

    created = client.post(
        "/api/v1/admin/models",
        headers=headers,
        json={
            "name": "deepseek-chat",
            "provider": "deepseek",
            "model": "deepseek-chat",
            "base_url": "https://api.deepseek.com",
            "api_key_env": "XINGCE_AI_API_KEY",
        },
    )
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["name"] == "deepseek-chat"
    assert body["api_key_env"] == "XINGCE_AI_API_KEY"
    assert body["api_key_masked"] == "sk-****5678"
    assert body["configured"] is True
    assert "sk-abcd1234efgh5678" not in created.text

    listed = client.get("/api/v1/admin/models", headers=headers)
    assert listed.status_code == 200, listed.text
    assert len(listed.json()) == 1

    duplicate = client.post(
        "/api/v1/admin/models",
        headers=headers,
        json={"name": "deepseek-chat", "provider": "deepseek", "model": "deepseek-chat"},
    )
    assert duplicate.status_code == 400, duplicate.text

    updated = client.patch(
        f"/api/v1/admin/models/{body['id']}",
        headers=headers,
        json={"enabled": False, "provider": "deepseek-cn"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["enabled"] is False
    assert updated.json()["provider"] == "deepseek-cn"
    assert updated.json()["configured"] is False

    deleted = client.delete(f"/api/v1/admin/models/{body['id']}", headers=headers)
    assert deleted.status_code == 200, deleted.text
    assert client.get("/api/v1/admin/models", headers=headers).json() == []


def test_model_without_key_has_no_mask(client, isolated_db, monkeypatch):  # noqa: F811
    headers = _headers(isolated_db)
    monkeypatch.delenv("ADMIN_MISSING_KEY", raising=False)
    created = client.post(
        "/api/v1/admin/models",
        headers=headers,
        json={
            "name": "no-key-model",
            "provider": "openai",
            "model": "gpt-4o-mini",
            "api_key_env": "ADMIN_MISSING_KEY",
        },
    )
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["api_key_masked"] is None
    assert body["configured"] is False


def test_delete_model_referenced_by_distill_task_fails(client, isolated_db):  # noqa: F811
    headers = _headers(isolated_db)
    created = client.post(
        "/api/v1/admin/models",
        headers=headers,
        json={"name": "busy-model", "provider": "deepseek", "model": "deepseek-chat"},
    )
    assert created.status_code == 200, created.text
    model_id = created.json()["id"]
    isolated_db.add(DistillTask(model_config_id=model_id, status="pending"))
    isolated_db.flush()

    blocked = client.delete(f"/api/v1/admin/models/{model_id}", headers=headers)
    assert blocked.status_code == 400, blocked.text
    assert "引用" in blocked.json()["detail"]


def test_model_test_endpoint_without_key(client, isolated_db, monkeypatch):  # noqa: F811
    headers = _headers(isolated_db)
    monkeypatch.delenv("ADMIN_TEST_KEY", raising=False)
    created = client.post(
        "/api/v1/admin/models",
        headers=headers,
        json={
            "name": "test-model",
            "provider": "openai",
            "model": "gpt-4o-mini",
            "base_url": "https://example.invalid",
            "api_key_env": "ADMIN_TEST_KEY",
        },
    )
    assert created.status_code == 200, created.text
    model_id = created.json()["id"]

    probed = client.post(f"/api/v1/admin/models/{model_id}/test", headers=headers)
    assert probed.status_code == 200, probed.text
    payload = probed.json()
    assert payload["ok"] is False
    assert payload["latency_ms"] is None
    assert payload["sample"] == "未配置 API Key"


# --------------------------------------------------------------------------- #
# B. prompt versions
# --------------------------------------------------------------------------- #
def test_prompt_version_crud_and_grouping(client, isolated_db):  # noqa: F811
    headers = _headers(isolated_db)
    first = client.post(
        "/api/v1/admin/prompts",
        headers=headers,
        json={"name": "judge", "version": "v1", "content": "你是判卷老师，请给出结论。"},
    )
    assert first.status_code == 200, first.text
    first_id = first.json()["id"]

    duplicate = client.post(
        "/api/v1/admin/prompts",
        headers=headers,
        json={"name": "judge", "version": "v1", "content": "重复版本"},
    )
    assert duplicate.status_code == 400, duplicate.text

    second = client.post(
        "/api/v1/admin/prompts",
        headers=headers,
        json={"name": "judge", "version": "v2", "content": "你是判卷老师，请给出结论与解析。"},
    )
    assert second.status_code == 200, second.text

    groups = client.get("/api/v1/admin/prompts", headers=headers)
    assert groups.status_code == 200, groups.text
    payload = groups.json()
    assert len(payload) == 1
    assert payload[0]["name"] == "judge"
    assert payload[0]["version_count"] == 2
    assert payload[0]["latest_version"] == "v2"
    assert len(payload[0]["versions"]) == 2

    versions = client.get("/api/v1/admin/prompts/judge", headers=headers)
    assert versions.status_code == 200, versions.text
    rows = versions.json()
    assert [row["version"] for row in rows] == ["v2", "v1"]
    assert rows[0]["content"]

    deleted = client.delete(f"/api/v1/admin/prompts/{first_id}", headers=headers)
    assert deleted.status_code == 200, deleted.text
    assert len(client.get("/api/v1/admin/prompts/judge", headers=headers).json()) == 1


def test_prompt_preview_without_model_key(client, isolated_db, monkeypatch):  # noqa: F811
    headers = _headers(isolated_db)
    _seed_question(isolated_db, qid="PREVIEW-001")
    client.post(
        "/api/v1/admin/prompts",
        headers=headers,
        json={"name": "judge", "version": "v1", "content": "你是判卷老师，请给出结论。"},
    )
    # No usable model credentials in this test: the preview must not call out.
    monkeypatch.setattr(admin_config_service, "current_ai_api_key", lambda: "")
    monkeypatch.setattr(admin_config_service, "current_ai_base_url", lambda: "")

    preview = client.post(
        "/api/v1/admin/prompts/judge/preview", headers=headers, json={"qid": "PREVIEW-001"}
    )
    assert preview.status_code == 200, preview.text
    payload = preview.json()
    assert payload["model_called"] is False
    assert payload["ok"] is False
    assert "行政法效力" in payload["sample"]
    assert len(payload["sample"]) <= 500


# --------------------------------------------------------------------------- #
# C. system logs
# --------------------------------------------------------------------------- #
def _seed_logs(db):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    rows = [
        SystemLog(level="INFO", message="startup ok", created_at=now),
        SystemLog(level="INFO", message="index rebuilt", created_at=now + timedelta(seconds=1)),
        SystemLog(level="INFO", message="import finished", created_at=now + timedelta(seconds=2)),
        SystemLog(level="WARNING", message="slow query detected", created_at=now + timedelta(seconds=3)),
        SystemLog(level="ERROR", message="distill failed", created_at=now + timedelta(seconds=4)),
    ]
    for row in rows:
        db.add(row)
    db.flush()
    return rows


def test_logs_filter_pagination_and_summary(client, isolated_db):  # noqa: F811
    headers = _headers(isolated_db)
    _seed_logs(isolated_db)

    everything = client.get("/api/v1/admin/logs", headers=headers)
    assert everything.status_code == 200, everything.text
    assert everything.json()["total"] == 5
    messages = [item["message"] for item in everything.json()["items"]]
    assert messages[0] == "distill failed"

    only_info = client.get("/api/v1/admin/logs", headers=headers, params={"level": "INFO"})
    assert only_info.status_code == 200, only_info.text
    assert only_info.json()["total"] == 3
    assert {item["level"] for item in only_info.json()["items"]} == {"INFO"}

    multi = client.get(
        "/api/v1/admin/logs", headers=headers, params={"level": "INFO,ERROR"}
    )
    assert multi.json()["total"] == 4

    searched = client.get("/api/v1/admin/logs", headers=headers, params={"q": "distill"})
    assert searched.json()["total"] == 1
    assert searched.json()["items"][0]["message"] == "distill failed"

    page = client.get("/api/v1/admin/logs", headers=headers, params={"limit": 2})
    assert page.json()["total"] == 5
    assert len(page.json()["items"]) == 2

    offset = client.get(
        "/api/v1/admin/logs", headers=headers, params={"limit": 2, "offset": 2}
    )
    assert offset.json()["total"] == 5
    assert offset.json()["items"][0]["message"] == "import finished"

    summary = client.get("/api/v1/admin/logs/summary", headers=headers)
    assert summary.status_code == 200, summary.text
    payload = summary.json()
    assert payload["levels"]["INFO"] == 3
    assert payload["levels"]["WARNING"] == 1
    assert payload["levels"]["ERROR"] == 1
    assert payload["total"] == 5
    assert len(payload["daily"]) == 7
    assert sum(day["count"] for day in payload["daily"]) == 5


# --------------------------------------------------------------------------- #
# D. settings
# --------------------------------------------------------------------------- #
def test_settings_read_and_update(client, isolated_db, monkeypatch):  # noqa: F811
    headers = _headers(isolated_db)
    monkeypatch.setenv("XINGCE_AI_API_KEY", "sk-plaintext-should-never-leak")

    fetched = client.get("/api/v1/admin/settings", headers=headers)
    assert fetched.status_code == 200, fetched.text
    payload = fetched.json()
    for field in (
        "db_path",
        "db_size_bytes",
        "question_count",
        "paper_count",
        "knowledge_card_count",
        "user_count",
        "distill_pending",
        "ai_base_url_masked",
        "ai_model",
        "ai_enabled",
        "allow_admin_self_register",
        "github_staging_path",
        "data_dir",
    ):
        assert field in payload, field
    assert "sk-plaintext-should-never-leak" not in fetched.text
    assert "ai_api_key" not in payload
    assert payload["note"]

    updated = client.patch(
        "/api/v1/admin/settings", headers=headers, json={"allow_admin_self_register": True}
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["allow_admin_self_register"] is True
    assert updated.json()["note"]

    again = client.get("/api/v1/admin/settings", headers=headers)
    assert again.json()["allow_admin_self_register"] is True

    # restore the process-wide default so other tests are unaffected
    client.patch(
        "/api/v1/admin/settings", headers=headers, json={"allow_admin_self_register": False}
    )
    assert client.get("/api/v1/admin/settings", headers=headers).json()[
        "allow_admin_self_register"
    ] is False
