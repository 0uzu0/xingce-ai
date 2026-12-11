"""Request correlation, opt-in response envelopes, and in-process rate limits.

The middleware is deliberately dependency-free (no Redis / rate-limit package):
the token bucket is a fixed-window counter held in memory, which is sufficient
for a single-process deployment and can later be swapped for Redis.
"""
from __future__ import annotations

import json
import os
import time
from collections import defaultdict
from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from app.config import settings
from app.errors import (
    REQUEST_ID_HEADER,
    RateLimitError,
    build_error_body,
    ensure_request_id,
    error_code_for,
)

# Routes that stay byte-for-byte native FastAPI when envelopes are disabled.
# /api/v1/health is intentionally included in envelopes when the opt-in flag is
# enabled; when disabled it remains a bare response like all other endpoints.
PASSTHROUGH_PATHS = {"/health", "/openapi.json", "/docs", "/redoc"}
PASSTHROUGH_PREFIXES = ("/docs/", "/redoc/")


def _is_passthrough(path: str) -> bool:
    return path in PASSTHROUGH_PATHS or path.startswith(PASSTHROUGH_PREFIXES)


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _envelope_enabled() -> bool:
    """Read the flag on every request so runtime env changes are honoured."""
    return _env_bool("XINGCE_ENVELOPE_ENABLED", settings.envelope_enabled)


def envelope_enabled_for_request(request: Request | None = None) -> bool:
    """Public helper used by error handlers to choose numeric vs legacy code."""
    return _envelope_enabled()


def _rate_limit_enabled() -> bool:
    return _env_bool("XINGCE_RATE_LIMIT_ENABLED", settings.rate_limit_enabled)


def _is_login(path: str) -> bool:
    return path.endswith("/auth/login")


def _is_ai(path: str) -> bool:
    return "/ai/" in path or path.endswith("/ai") or "/tutor/" in path or path.endswith("/tutor")


class _FixedWindowLimiter:
    """Minimal in-memory IP+path request counter.

    Production note: use Redis (or another shared store) when running more than
    one worker so limits apply cluster-wide instead of per process.
    """

    def __init__(self) -> None:
        self._counts: dict[tuple[str, str, int], int] = defaultdict(int)
        self._window_start: float = time.monotonic()

    def allow(self, key: str, limit: int, window_seconds: int = 60) -> bool:
        now = time.monotonic()
        if now - self._window_start >= window_seconds:
            self._counts.clear()
            self._window_start = now
        bucket = (key, "window", int(self._window_start))
        self._counts[bucket] += 1
        return self._counts[bucket] <= limit


limiter = _FixedWindowLimiter()


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",", 1)[0].strip()
    return request.client.host if request.client else "unknown"


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach request IDs and optionally wrap successful responses.

    Error responses are always normalized here as a safety net for errors
    raised before/around the registered exception handlers.
    """

    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)

    async def dispatch(self, request: Request, call_next):
        rid = ensure_request_id(request)
        path = request.url.path
        native = _is_passthrough(path)
        envelope_enabled = _envelope_enabled() and not native

        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = rid

        # BaseHTTPMiddleware returns a streaming wrapper, so collect its body
        # before deciding whether to wrap or normalize the response.
        body = b""
        async for chunk in response.body_iterator:
            if isinstance(chunk, bytes):
                body += chunk
            else:
                body += str(chunk).encode("utf-8")

        content_type = response.headers.get("content-type", "")
        if "json" not in content_type.lower() or not body:
            return Response(
                content=body,
                status_code=response.status_code,
                headers=dict(response.headers),
                media_type=None,
            )

        try:
            payload: Any = json.loads(body)
        except (ValueError, TypeError):
            return Response(
                content=body,
                status_code=response.status_code,
                headers=dict(response.headers),
                media_type=None,
            )

        status = response.status_code
        is_error = status >= 400 or (
            isinstance(payload, dict)
            and (
                "error_code" in payload
                or (
                    "message" in payload
                    and "request_id" in payload
                    and str(payload.get("code", "0")).isdigit()
                )
            )
        )
        if is_error and isinstance(payload, dict):
            normalized = dict(payload)
            normalized.setdefault("detail", normalized.get("message", "request failed"))
            normalized.setdefault("message", normalized.get("detail", "request failed"))
            normalized.setdefault("error_code", error_code_for(status))
            normalized.setdefault("code", error_code_for(status))
            normalized["request_id"] = rid
            return JSONResponse(
                status_code=status,
                content=normalized,
                headers=dict(response.headers),
                media_type="application/json",
            )

        if not envelope_enabled or status >= 400:
            return Response(
                content=body,
                status_code=status,
                headers=dict(response.headers),
                media_type=None,
            )

        wrapped = {
            "code": 0,
            "message": "success",
            "data": payload,
            "request_id": rid,
        }
        return JSONResponse(
            status_code=status,
            content=wrapped,
            headers=dict(response.headers),
            media_type="application/json",
        )


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Fixed-window limiter: login 10/min, AI 30/min, configurable via env."""

    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if not _rate_limit_enabled() or _is_passthrough(path):
            return await call_next(request)

        limit = 0
        label = ""
        if _is_login(path):
            limit = settings.login_rate_limit_per_minute
            label = "login"
        elif _is_ai(path):
            limit = settings.ai_rate_limit_per_minute
            label = "ai"
        if limit <= 0:
            return await call_next(request)

        key = f"{client_ip(request)}|{label}|{path}"
        if not limiter.allow(key, limit):
            rid = ensure_request_id(request)
            error = RateLimitError("Too many requests")
            content = build_error_body(
                request,
                429,
                error.message,
                legacy_code=error.code,
            )
            return JSONResponse(
                status_code=429,
                content=content,
                headers={
                    REQUEST_ID_HEADER: rid,
                    "Retry-After": "60",
                    "X-RateLimit-Limit": str(limit),
                    "X-RateLimit-Window": "60",
                },
            )
        return await call_next(request)
