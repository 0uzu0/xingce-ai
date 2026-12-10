"""Password hashing and JWT using only the Python standard library."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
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


def create_access_token(subject: str | int, role: str = "student") -> tuple[str, int]:
    """Return (token, expires_in_seconds) for a user subject."""
    expires_in = max(1, int(settings.access_token_expire_minutes) * 60)
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {"sub": str(subject), "role": role, "iat": now, "exp": now + expires_in}
    segments = [
        _b64url(json.dumps(part, separators=(",", ":"), sort_keys=True).encode("utf-8"))
        for part in (header, payload)
    ]
    signature = hmac.new(
        settings.secret_key.encode("utf-8"),
        ".".join(segments).encode("ascii"),
        hashlib.sha256,
    ).digest()
    segments.append(_b64url(signature))
    return ".".join(segments), expires_in


def decode_access_token(token: str) -> dict[str, Any]:
    parts = token.split(".")
    if len(parts) != 3:
        raise AuthError("Malformed bearer token")
    header_part, payload_part, signature = parts
    expected = _b64url(
        hmac.new(
            settings.secret_key.encode("utf-8"),
            f"{header_part}.{payload_part}".encode("ascii"),
            hashlib.sha256,
        ).digest()
    )
    if not hmac.compare_digest(signature, expected):
        raise AuthError("Invalid token signature")
    try:
        header = json.loads(_b64url_decode(header_part))
        payload = json.loads(_b64url_decode(payload_part))
    except (ValueError, TypeError) as exc:
        raise AuthError("Invalid token payload") from exc
    if header.get("alg") != "HS256" or header.get("typ") != "JWT":
        raise AuthError("Unsupported token algorithm")
    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or time.time() >= exp:
        raise AuthError("Token expired")
    return payload


def authenticate_user(db: Session, email: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == email.lower().strip()))
    if user is None or not user.is_active or not verify_password(password, user.hashed_password):
        raise AuthError("Incorrect email or password")
    return user


def register_user(
    db: Session,
    email: str,
    password: str,
    full_name: str | None = None,
    role: str = "student",
) -> User:
    email = email.strip().lower()
    if not EMAIL_RE.match(email):
        raise AuthError("Invalid email address")
    if db.scalar(select(User).where(User.email == email)) is not None:
        raise AuthError("Email already registered")
    if role not in {"student", "teacher", "admin"}:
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
    return {"access_token": token, "token_type": "bearer", "expires_in": expires_in}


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
