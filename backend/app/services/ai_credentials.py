"""Runtime AI credentials: environment variables win, the database is the fallback.

The web UI can store a base URL, a model name and an API key. The key is
encrypted with Fernet, keyed from ``XINGCE_JWT_SECRET`` (derived with SHA-256),
so the database alone does not reveal it. An operator can still pin credentials
through the environment — those always take precedence and are never written to
the database.

The resolved values are cached in-process because they are read on every model
call; :func:`refresh_from_db` reloads the cache at startup and after any update.
"""
from __future__ import annotations

import base64
import hashlib
import os
import threading

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from app.config import settings

SINGLETON_ID = 1

_lock = threading.Lock()
_cache: dict[str, str] = {"base_url": "", "model": "", "api_key": ""}


# --------------------------------------------------------------------------- #
# Encryption
# --------------------------------------------------------------------------- #
def _fernet() -> Fernet:
    """Derive a stable Fernet key from the JWT secret."""
    digest = hashlib.sha256((settings.jwt_secret or "").encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plaintext: str) -> str:
    """Encrypt ``plaintext`` for storage; returns a URL-safe token."""
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(token: str | None) -> str:
    """Decrypt a stored token; returns "" when it is missing or unreadable."""
    if not token:
        return ""
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        # A rotated JWT secret makes old tokens unreadable: treat as unset.
        return ""


def mask_secret(secret: str | None) -> str | None:
    """Return a display-safe hint such as ``sk-…9f2a`` (never the full key)."""
    value = (secret or "").strip()
    if not value:
        return None
    if len(value) <= 8:
        return "…"
    return f"{value[:3]}…{value[-4:]}"


# --------------------------------------------------------------------------- #
# Environment
# --------------------------------------------------------------------------- #
def _env(name: str, legacy: str) -> str:
    return (os.getenv(name) or os.getenv(legacy) or "").strip()


def env_base_url() -> str:
    return _env("XINGCE_AI_BASE_URL", "OPENAI_BASE_URL")


def env_api_key() -> str:
    return _env("XINGCE_AI_API_KEY", "OPENAI_API_KEY")


def env_model() -> str:
    return _env("XINGCE_AI_MODEL", "OPENAI_MODEL")


# --------------------------------------------------------------------------- #
# Resolution
# --------------------------------------------------------------------------- #
def get_base_url() -> str:
    return env_base_url() or _cache["base_url"]


def get_api_key() -> str:
    return env_api_key() or _cache["api_key"]


def get_model() -> str:
    return env_model() or _cache["model"]


def is_enabled() -> bool:
    """True when both a base URL and a key are resolvable."""
    return bool(get_base_url() and get_api_key())


def key_source() -> str:
    """Where the effective key comes from: ``env``, ``database`` or ``none``."""
    if env_api_key():
        return "env"
    return "database" if _cache["api_key"] else "none"


def stored_hint() -> str | None:
    """Display hint for the stored key, or None when nothing is stored."""
    return mask_secret(_cache["api_key"])


def refresh_from_db(db: Session) -> dict[str, str]:
    """Reload the cache from the singleton row (missing row = empty values).

    A database without the table (older schema, read-only volume) simply leaves
    the cache empty instead of breaking startup.
    """
    from sqlalchemy.exc import SQLAlchemyError

    from app.models import AiSettings

    try:
        row = db.get(AiSettings, SINGLETON_ID)
    except SQLAlchemyError:
        row = None
    values = {
        "base_url": (row.base_url or "").strip() if row else "",
        "model": (row.model or "").strip() if row else "",
        "api_key": decrypt_secret(row.api_key_encrypted if row else None),
    }
    with _lock:
        _cache.update(values)
    return dict(values)


def store(
    db: Session,
    *,
    base_url: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
    clear_api_key: bool = False,
    updated_by: int | None = None,
):
    """Persist AI settings; ``None`` leaves a field unchanged.

    Args:
        db: Active session; the caller owns commit/rollback.
        base_url: New base URL; empty string clears it.
        model: New model name; empty string clears it.
        api_key: New plaintext key; encrypted before storage.
        clear_api_key: Remove the stored key (takes precedence over ``api_key``).
        updated_by: Admin user id, for auditing.

    Returns:
        The upserted ``AiSettings`` row.
    """
    from app.models import AiSettings

    row = db.get(AiSettings, SINGLETON_ID)
    if row is None:
        row = AiSettings(id=SINGLETON_ID)
        db.add(row)
    if base_url is not None:
        row.base_url = base_url.strip() or None
    if model is not None:
        row.model = model.strip() or None
    if clear_api_key:
        row.api_key_encrypted = None
        row.api_key_hint = None
    elif api_key is not None:
        value = api_key.strip()
        if value:
            row.api_key_encrypted = encrypt_secret(value)
            row.api_key_hint = mask_secret(value)
        else:
            row.api_key_encrypted = None
            row.api_key_hint = None
    row.updated_by = updated_by
    db.flush()
    refresh_from_db(db)
    return row


def reset_cache() -> None:
    """Drop the in-process cache (tests and process restarts)."""
    with _lock:
        _cache.update({"base_url": "", "model": "", "api_key": ""})
