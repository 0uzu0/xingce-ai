"""Application factory: API prefix, CORS, structured logging, global errors."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.router import router as v1_router
from app.config import settings
from app.errors import (
    AppError,
    app_exception_handler,
    http_exception_handler,
    unexpected_exception_handler,
    validation_exception_handler,
)
from app.middleware import RateLimitMiddleware, RequestContextMiddleware
from app.observability import JsonFormatter, configure_logging


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    from app.database import SessionLocal, engine, ensure_additive_columns, reconcile_legacy_columns
    from app.models import Base
    from app.services.search_service import ensure_fts

    Base.metadata.create_all(bind=engine)
    ensure_fts(engine)
    # Heal pre-rename column names (e.g. sync_changes.history_id) so staging
    # syncs keep working on databases created by an older schema.
    reconcile_legacy_columns(engine)
    # ``create_all`` never alters existing tables; add the columns a locally
    # created SQLite database is missing (deployments use alembic instead).
    ensure_additive_columns(engine)

    if settings.admin_email and settings.admin_password:
        from app.database import SessionLocal
        from app.services.auth_service import AuthError, ensure_admin

        with SessionLocal() as db:
            try:
                ensure_admin(db, settings.admin_email, settings.admin_password)
                logging.getLogger("xingce.auth").info(
                    "bootstrap administrator ensured", extra={"email": settings.admin_email}
                )
            except AuthError as exc:
                logging.getLogger("xingce.auth").warning(
                    "bootstrap administrator skipped: %s", exc
                )

    # Per-repository scheduled sync runs in-process; disabled unless configured.
    auto_sync_stop = asyncio.Event()
    auto_sync_task: asyncio.Task | None = None
    if settings.auto_sync_enabled:
        from app.services.auto_sync_service import auto_sync_loop

        auto_sync_task = asyncio.create_task(
            auto_sync_loop(auto_sync_stop, SessionLocal, settings.auto_sync_tick_seconds)
        )
    yield
    if auto_sync_task is not None:
        auto_sync_stop.set()
        auto_sync_task.cancel()
        with suppress(asyncio.CancelledError):
            await auto_sync_task


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(
        title="Xingce AI Backend",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials="*" not in settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # Outer middleware runs last on the way out: rate-limit errors get the
    # request ID and envelope treatment from RequestContextMiddleware.
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(RateLimitMiddleware)
    app.add_exception_handler(AppError, app_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(Exception, unexpected_exception_handler)
    app.include_router(v1_router, prefix="/api/v1")
    return app


app = create_app()
