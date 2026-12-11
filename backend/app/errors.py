"""HTTP exceptions and global handlers that emit one uniform error contract.

Every error body has a numeric ``code``, a human-readable ``message``, a
``request_id``, and the legacy ``detail`` plus string ``legacy_code`` fields
for backwards compatibility. New clients should read ``code`` as the stable
numeric wire code (40000, 40100, ...); old clients can still read ``detail``.
"""
from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.observability import redact_sensitive

REQUEST_ID_HEADER = "X-Request-ID"


def ensure_request_id(request: Request) -> str:
    """Return the request ID, generating and persisting one on first access."""
    from uuid import uuid4

    rid = getattr(request.state, "request_id", None)
    if not isinstance(rid, str) or not rid:
        incoming = request.headers.get(REQUEST_ID_HEADER, "").strip()
        rid = incoming[:128] or uuid4().hex
        request.state.request_id = rid
    return rid


def request_id_for(request: Request) -> str:
    """Read-only variant for handlers that must not mint a new ID."""
    rid = getattr(request.state, "request_id", None)
    if isinstance(rid, str) and rid:
        return rid
    incoming = request.headers.get(REQUEST_ID_HEADER, "").strip()
    return incoming[:128] or "unknown"

# Stable numeric wire codes per HTTP status (plus a safe fallback).
STATUS_ERROR_CODES: dict[int, int] = {
    400: 40000,
    401: 40100,
    403: 40300,
    404: 40400,
    409: 40900,
    422: 42200,
    429: 42900,
    500: 50000,
}
LEGACY_CODE_BY_STATUS: dict[int, str] = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    409: "conflict",
    422: "validation_error",
    429: "rate_limit_exceeded",
    500: "internal_error",
    502: "bad_gateway",
}


def error_code_for(status_code: int) -> int:
    """Return the numeric error code for an HTTP status."""
    return STATUS_ERROR_CODES.get(status_code, 50000)


def build_error_body(
    request: Request,
    status_code: int,
    message: str,
    *,
    details: Any = None,
    legacy_code: str | None = None,
) -> dict[str, Any]:
    """Build the shared error payload, including the legacy ``code`` field."""
    rid = request_id_for(request)
    code = error_code_for(status_code)
    body: dict[str, Any] = {
        "detail": message,
        "code": code,
        "error_code": code,
        "message": message,
        "request_id": rid,
    }
    # Legacy clients expect a string `code` when envelopes are disabled. Keep
    # the numeric contract as `code` whenever the envelope opt-in is active.
    from app.middleware import envelope_enabled_for_request

    if not envelope_enabled_for_request(request):
        body["code"] = (
            legacy_code or LEGACY_CODE_BY_STATUS.get(status_code, "http_error")
        )
        body["error_code"] = code
    if details is not None:
        body["data"] = details
    return body


class AppError(Exception):
    status_code = 500
    code = "internal_error"

    def __init__(self, message: str, details: object | None = None):
        super().__init__(message)
        self.message = message
        self.details = details


class BadRequestError(AppError):
    status_code = 400
    code = "bad_request"


class UnauthorizedError(AppError):
    status_code = 401
    code = "unauthorized"


class ForbiddenError(AppError):
    status_code = 403
    code = "forbidden"


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class RateLimitError(AppError):
    status_code = 429
    code = "rate_limit_exceeded"


class BadGatewayError(AppError):
    status_code = 502
    code = "bad_gateway"


def _log_error(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    event: str = "request_error",
) -> None:
    from app.observability import log_event

    rid = request_id_for(request)
    log_event(
        "ERROR",
        event,
        None,
        request_id=rid,
        path=request.url.path,
        method=request.method,
        status_code=status_code,
        code=code,
        error=redact_sensitive(message),
    )


async def app_exception_handler(request: Request, exc: AppError) -> JSONResponse:
    _log_error(request, exc.status_code, exc.code, exc.message)
    content = build_error_body(
        request,
        exc.status_code,
        exc.message,
        details=exc.details,
        legacy_code=exc.code,
    )
    headers = {"X-Request-ID": content["request_id"]}
    if exc.status_code == 401:
        headers["WWW-Authenticate"] = "Bearer"
    return JSONResponse(
        status_code=exc.status_code,
        content=content,
        headers=headers,
    )


async def http_exception_handler(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    """Convert Starlette/FastAPI HTTP errors into the uniform error envelope."""
    detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
    legacy_code = LEGACY_CODE_BY_STATUS.get(exc.status_code, "http_error")
    _log_error(request, exc.status_code, legacy_code, detail)
    content = build_error_body(
        request,
        exc.status_code,
        detail,
        legacy_code=legacy_code,
    )
    headers = {"X-Request-ID": content["request_id"]}
    existing = getattr(exc, "headers", None)
    if existing:
        headers.update(existing)
    if exc.status_code == 401:
        headers.setdefault("WWW-Authenticate", "Bearer")
    return JSONResponse(
        status_code=exc.status_code,
        content=content,
        headers=headers,
    )


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    message = "Validation failed"
    _log_error(request, 422, "validation_error", str(exc))
    content = build_error_body(
        request,
        422,
        message,
        details=redact_sensitive(exc.errors()),
        legacy_code="validation_error",
    )
    return JSONResponse(
        status_code=422,
        content=content,
        headers={"X-Request-ID": content["request_id"]},
    )


async def unexpected_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    _log_error(request, 500, "internal_error", str(exc), "unhandled_exception")
    content = build_error_body(
        request,
        500,
        "internal server error",
        legacy_code="internal_error",
    )
    return JSONResponse(
        status_code=500,
        content=content,
        headers={"X-Request-ID": content["request_id"]},
    )
