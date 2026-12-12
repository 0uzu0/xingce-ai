"""AI credentials: encrypted storage, environment precedence, masked display."""
from __future__ import annotations

import pytest

from tests._task05_fixtures import admin_headers, pytestmark, task05_api  # noqa: F401

from app.models import AiSettings
from app.services import ai_credentials

api = task05_api("ai_credentials")

_ENV_NAMES = (
    "XINGCE_AI_API_KEY",
    "OPENAI_API_KEY",
    "XINGCE_AI_BASE_URL",
    "OPENAI_BASE_URL",
    "XINGCE_AI_MODEL",
    "OPENAI_MODEL",
)


@pytest.fixture(autouse=True)
def _clean_credentials(monkeypatch):
    """Each test starts with no environment credentials and an empty cache."""
    for name in _ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    ai_credentials.reset_cache()
    yield
    ai_credentials.reset_cache()


def test_encrypt_roundtrip_and_tamper():
    token = ai_credentials.encrypt_secret("sk-secret-1234")
    assert token != "sk-secret-1234"
    assert "sk-secret-1234" not in token
    assert ai_credentials.decrypt_secret(token) == "sk-secret-1234"
    assert ai_credentials.decrypt_secret(token[:-4] + "AAAA") == ""
    assert ai_credentials.decrypt_secret(None) == ""
    assert ai_credentials.decrypt_secret("") == ""


def test_mask_secret_keeps_only_a_hint():
    assert ai_credentials.mask_secret("sk-abcdefghijkl9f2a") == "sk-…9f2a"
    assert ai_credentials.mask_secret("short") == "…"
    assert ai_credentials.mask_secret("") is None
    assert ai_credentials.mask_secret(None) is None


def test_settings_store_encrypts_key(api):
    client, db = api
    headers = admin_headers(db)

    response = client.patch(
        "/api/v1/admin/settings",
        json={
            "ai_base_url": "https://api.example.com/v1",
            "ai_model": "deepseek-chat",
            "ai_api_key": "sk-live-abcdef123456",
        },
        headers=headers,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ai_key_source"] == "database"
    assert body["ai_api_key_masked"] == "sk-…3456"
    assert body["ai_base_url"] == "https://api.example.com/v1"
    assert body["ai_model"] == "deepseek-chat"
    assert body["ai_enabled"] is True
    # The plaintext key must never travel back over the wire.
    assert "sk-live-abcdef123456" not in response.text

    row = db.get(AiSettings, 1)
    assert row is not None
    assert row.api_key_encrypted
    assert "sk-live-abcdef123456" not in row.api_key_encrypted
    assert ai_credentials.decrypt_secret(row.api_key_encrypted) == "sk-live-abcdef123456"
    assert ai_credentials.is_enabled() is True


def test_environment_wins_over_stored_key(api, monkeypatch):
    client, db = api
    headers = admin_headers(db)
    client.patch(
        "/api/v1/admin/settings",
        json={"ai_base_url": "https://db.example.com", "ai_api_key": "sk-db-key-9999"},
        headers=headers,
    )

    monkeypatch.setenv("XINGCE_AI_API_KEY", "sk-env-key-1111")
    body = client.get("/api/v1/admin/settings", headers=headers).json()

    assert body["ai_key_source"] == "env"
    assert body["ai_api_key_masked"] == "sk-…1111"
    assert ai_credentials.get_api_key() == "sk-env-key-1111"
    # The stored key is untouched and comes back once the env var is gone.
    monkeypatch.delenv("XINGCE_AI_API_KEY")
    assert ai_credentials.get_api_key() == "sk-db-key-9999"


def test_clear_stored_key(api):
    client, db = api
    headers = admin_headers(db)
    client.patch(
        "/api/v1/admin/settings",
        json={"ai_base_url": "https://api.example.com/v1", "ai_api_key": "sk-live-abcdef123456"},
        headers=headers,
    )

    response = client.patch(
        "/api/v1/admin/settings", json={"clear_ai_api_key": True}, headers=headers
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ai_api_key_masked"] is None
    assert body["ai_key_source"] == "none"
    assert body["ai_enabled"] is False
    assert db.get(AiSettings, 1).api_key_encrypted is None
    assert ai_credentials.get_api_key() == ""


def test_refresh_from_db_restores_cache(api):
    """A fresh process must pick the stored key back up from the database."""
    client, db = api
    headers = admin_headers(db)
    client.patch(
        "/api/v1/admin/settings",
        json={"ai_base_url": "https://api.example.com/v1", "ai_api_key": "sk-live-abcdef123456"},
        headers=headers,
    )

    ai_credentials.reset_cache()
    assert ai_credentials.is_enabled() is False

    ai_credentials.refresh_from_db(db)
    assert ai_credentials.get_base_url() == "https://api.example.com/v1"
    assert ai_credentials.get_api_key() == "sk-live-abcdef123456"
    assert ai_credentials.is_enabled() is True


def test_empty_key_value_clears_storage(api):
    client, db = api
    headers = admin_headers(db)
    client.patch(
        "/api/v1/admin/settings", json={"ai_api_key": "sk-live-abcdef123456"}, headers=headers
    )

    body = client.patch(
        "/api/v1/admin/settings", json={"ai_api_key": ""}, headers=headers
    ).json()

    assert body["ai_api_key_masked"] is None
    assert body["ai_key_source"] == "none"
