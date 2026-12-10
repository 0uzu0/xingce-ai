"""HTTP exceptions and a single global handler with structured logging."""
from __future__ import annotations

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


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


class BadGatewayError(AppError):
    status_code = 502
    code = "bad_gateway"


async def app_exception_handler(request: Request, exc: AppError) -> JSONResponse:
    from app.observability import log_event

    log_event(
        "ERROR",
        "request_error",
        None,
        path=request.url.path,
        method=request.method,
        status_code=exc.status_code,
        code=exc.code,
        error=exc.message,
    )
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.message, "code": exc.code, "data": exc.details},
    )


async def http_exception_handler(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    """Map FastAPI/Starlette HTTP errors into the uniform error envelope."""
    from app.observability import log_event

    detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
    code = "http_error" if exc.status_code < 500 else "internal_error"
    log_event(
        "ERROR",
        "request_error",
        None,
        path=request.url.path,
        method=request.method,
        status_code=exc.status_code,
        code=code,
        error=detail,
    )
    headers = getattr(exc, "headers", None)
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": detail, "code": code},
        headers=headers,
    )


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    from app.observability import log_event

    log_event(
        "ERROR",
        "request_error",
        None,
        path=request.url.path,
        method=request.method,
        status_code=422,
        code="validation_error",
        error=str(exc),
    )
    return JSONResponse(
        status_code=422,
        content={
            "detail": "Validation failed",
            "code": "validation_error",
            "data": exc.errors(),
        },
    )


async def unexpected_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    from app.observability import log_event

    log_event(
        "ERROR",
        "unhandled_exception",
        None,
        path=request.url.path,
        method=request.method,
        error=str(exc),
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "internal server error", "code": "internal_error"},
    )
