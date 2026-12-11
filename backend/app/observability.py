"""Structured logging configuration (stdout JSON lines + system_logs table)."""
from __future__ import annotations

import json
import logging
import re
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
            payload["context"] = redact_sensitive(extra)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    if not any(isinstance(item, JsonFormatter) or getattr(getattr(item, "formatter", None), "__class__", None) is JsonFormatter for item in root.handlers):
        # Replace default text handlers so every emitted line is structured.
        root.handlers = [handler]


SENSITIVE_KEYWORDS = ("password", "token", "api_key", "secret", "authorization")
REDACTED = "***"


def redact_sensitive(value: Any) -> Any:
    """Recursively mask secrets in log context values."""
    if isinstance(value, dict):
        return {
            key: REDACTED if any(word in str(key).lower() for word in SENSITIVE_KEYWORDS) else redact_sensitive(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact_sensitive(item) for item in value]
    if isinstance(value, str) and any(word in value.lower() for word in SENSITIVE_KEYWORDS):
        # Mask Authorization-style header values and explicit key=value pairs.
        return re.sub(
            r"(?i)(authorization|password|token|api_key|secret)(\s*[:=]\s*|\s+)([^\s,;]+)",
            lambda m: f"{m.group(1)}{m.group(2)}{REDACTED}",
            value,
        )
    return value


def log_event(
    level: str,
    message: str,
    db: Session | None = None,
    logger_name: str = "xingce",
    **context: Any,
) -> None:
    safe_context = redact_sensitive(context)
    logger = logging.getLogger(logger_name)
    numeric = getattr(logging, level.upper(), logging.INFO)
    logger.log(numeric, message, extra={"context": safe_context or None})
    if db is None:
        return
    try:
        from app.models import SystemLog

        db.add(
            SystemLog(
                level=level.upper(),
                message=message,
                context_json=safe_context or None,
            )
        )
        db.flush()
    except Exception:  # logging must never break a request
        db.rollback()
