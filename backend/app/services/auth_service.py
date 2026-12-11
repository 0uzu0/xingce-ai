"""Password hashing and JWT using only the Python standard library."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import User


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PBKDF2_ROUNDS = 200_000
ACCESS_TOKEN_TYPE = "access"
REFRESH_TOKEN_TYPE = "refresh"

# Revoked refresh tokens live in memory for the single-process development
# setup. Swap this set for Redis in a multi-worker / production deployment.
_REVOKED_REFRESH_TOKENS: set[str] = set()


class AuthError(ValueError):
    """Invalid credentials, registration input, or token."""


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    if not password:
        raise AuthError("Password must not be empty")
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${_b64url(salt)}${_b64url(digest)}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, rounds, salt_b64, digest_b64 = encoded.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), _b64url_decode(salt_b64), int(rounds)
        )
        return hmac.compare_digest(digest, _b64url_decode(digest_b64))
    except (ValueError, TypeError):
        return False


def _signing_key(token_type: str) -> bytes:
    """Derive a distinct key per token type from the configured secret."""
    secret = settings.jwt_secret or settings.secret_key
    if secret == "dev-only-change-me":
        logging.getLogger("xingce.auth").warning(
            "Using the development JWT secret; set XINGCE_JWT_SECRET before production."
        )
    return (secret + f"|{token_type}").encode("utf-8")


def _create_token(
    subject: str | int,
    role: str,
    token_type: str,
    expires_in_seconds: int,
) -> tuple[str, int]:
    issued_at = int(time.time())
    header = {"alg": settings.jwt_algorithm, "typ": "JWT"}
    payload = {
        "sub": str(subject),
        "role": role,
        "type": token_type,
        "iat": issued_at,
        "exp": issued_at + expires_in_seconds,
    }
    encoded_header = _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    encoded_payload = _b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{encoded_header}.{encoded_payload}".encode("ascii")
    signature = hmac.new(_signing_key(token_type), signing_input, hashlib.sha256).digest()
    return f"{encoded_header}.{encoded_payload}.{_b64url(signature)}", expires_in_seconds


def _decode_token(token: str, token_type: str) -> dict[str, Any]:
    try:
        encoded_header, encoded_payload, encoded_signature = token.split(".")
        header = json.loads(_b64url_decode(encoded_header))
        payload = json.loads(_b64url_decode(encoded_payload))
        if header.get("alg") != settings.jwt_algorithm:
            raise AuthError("Invalid token algorithm")
        signing_input = f"{encoded_header}.{encoded_payload}".encode("ascii")
        expected = hmac.new(_signing_key(token_type), signing_input, hashlib.sha256).digest()
        if not hmac.compare_digest(_b64url_decode(encoded_signature), expected):
            raise AuthError("Invalid token signature")
        if payload.get("type") != token_type:
            raise AuthError("Invalid token type")
        if not payload.get("sub") or float(payload.get("exp", 0)) <= time.time():
            raise AuthError("Token expired")
        return payload
    except AuthError:
        raise
    except (ValueError, TypeError, KeyError) as exc:
        raise AuthError("Invalid token") from exc


def create_access_token(subject: str | int, role: str = "student") -> tuple[str, int]:
    """Return (token, expires_in_seconds) for the given subject and role."""
    return _create_token(
        subject,
        role,
        ACCESS_TOKEN_TYPE,
        settings.access_token_expire_minutes * 60,
    )


def decode_access_token(token: str) -> dict[str, Any]:
    return _decode_token(token, ACCESS_TOKEN_TYPE)


def create_refresh_token(subject: str | int, role: str = "student") -> tuple[str, int]:
    """Return (refresh_token, expires_in_seconds) valid for seven days by default."""
    return _create_token(
        subject,
        role,
        REFRESH_TOKEN_TYPE,
        settings.refresh_token_expire_minutes * 60,
    )


def decode_refresh_token(token: str) -> dict[str, Any]:
    """Validate a refresh token; revoked tokens are rejected."""
    payload = _decode_token(token, REFRESH_TOKEN_TYPE)
    if token in _REVOKED_REFRESH_TOKENS:
        raise AuthError("Refresh token has been revoked")
    return payload


def revoke_refresh_token(token: str) -> bool:
    """Revoke a refresh token in the in-memory set; returns True if newly revoked.

    In production this set must be replaced by Redis so revocation is shared
    across workers and survives restarts.
    """
    before = len(_REVOKED_REFRESH_TOKENS)
    _REVOKED_REFRESH_TOKENS.add(token)
    return len(_REVOKED_REFRESH_TOKENS) > before


def authenticate_user(db: Session, email: str, password: str) -> User:
    """Return the matching active user or raise AuthError."""
    email = (email or "").strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not user.is_active or not verify_password(password, user.hashed_password):
        raise AuthError("Invalid email or password")
    return user


def register_user(
    db: Session,
    email: str,
    password: str,
    full_name: str | None = None,
    role: str = "student",
) -> User:
    email = (email or "").strip().lower()
    if not EMAIL_RE.match(email):
        raise AuthError("Invalid email address")
    if len(password) < 8:
        raise AuthError("Password must be at least 8 characters")
    if role not in {"student", "admin"}:
        raise AuthError("Invalid role")
    if role == "admin" and not settings.allow_admin_self_register:
        # Admins are provisioned from XINGCE_ADMIN_EMAIL / XINGCE_ADMIN_PASSWORD
        # (see ensure_admin) so a public deployment cannot be taken over by
        # whoever registers first.
        raise AuthError("Admin registration is disabled")
    user = User(
        email=email,
        hashed_password=hash_password(password),
        full_name=full_name,
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def make_token_response(user: User) -> dict[str, Any]:
    token, expires_in = create_access_token(user.id, user.role)
    refresh_token, refresh_expires_in = create_refresh_token(user.id, user.role)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "refresh_token": refresh_token,
        "refresh_expires_in": refresh_expires_in,
    }


def ensure_admin(db: Session, email: str, password: str) -> User | None:
    """Create (or promote) the bootstrap administrator configured via env.

    Idempotent: an existing account only gets its role/is_active repaired, the
    password is never overwritten, so a password changed in the UI survives a
    container restart.
    """
    email = (email or "").strip().lower()
    if not email or not password:
        return None
    if not EMAIL_RE.match(email):
        raise AuthError("Invalid admin email address")
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(
            email=email,
            hashed_password=hash_password(password),
            full_name="Administrator",
            role="admin",
            is_active=True,
        )
        db.add(user)
    else:
        user.role = "admin"
        user.is_active = True
    db.commit()
    db.refresh(user)
    return user
