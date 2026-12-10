"""Structured logging configuration (stdout JSON lines + system_logs table)."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        extra = getattr(record, "context", None)
        if extra:
            payload["context"] = extra
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    if not any(isinstance(item, JsonFormatter) or getattr(getattr(item, "formatter", None), "__class__", None) is JsonFormatter for item in root.handlers):
        # Replace default text handlers so every emitted line is structured.
        root.handlers = [handler]


def log_event(
    level: str,
    message: str,
    db: Session | None = None,
    logger_name: str = "xingce",
    **context: Any,
) -> None:
    logger = logging.getLogger(logger_name)
    numeric = getattr(logging, level.upper(), logging.INFO)
    logger.log(numeric, message, extra={"context": context or None})
    if db is None:
        return
    try:
        from app.models import SystemLog

        db.add(
            SystemLog(
                level=level.upper(),
                message=message,
                context_json=context or None,
            )
        )
        db.flush()
    except Exception:  # logging must never break a request
        db.rollback()
