"""Admin configuration service.

Covers model configs, prompt versions, system logs and the read-only settings
summary used by the admin console. Secrets are never persisted: a model config
only stores the *name* of the environment variable that holds the key, and the
plaintext is read from `os.environ` on demand and echoed back masked.
"""
from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import DATA_DIR, settings
from app.services import ai_credentials
from app.errors import BadRequestError, NotFoundError
from app.models import (
    DistillTask,
    ExamPaper,
    KnowledgeCard,
    ModelConfig,
    PromptVersion,
    Question,
    SystemLog,
    User,
)

API_KEY_MASK_PREFIX = 3
API_KEY_MASK_SUFFIX = 4
API_KEY_MASK_FILL = "*" * 4
LOG_LEVELS = ("INFO", "WARNING", "ERROR")
CHAT_COMPLETIONS_PATH = "/chat/completions"
DEFAULT_TIMEOUT_SECONDS = 15.0
PROMPT_PREVIEW_LIMIT = 500
PROMPT_SNIPPET_LIMIT = 120
SETTINGS_NOTE = "仅本次进程生效，重启后恢复环境变量配置"


# --------------------------------------------------------------------------- #
# masking helpers
# --------------------------------------------------------------------------- #
def mask_secret(secret: str | None) -> str | None:
    """Return a masked echo of a secret (first 3 + last 4 characters)."""
    if not secret:
        return None
    text = secret.strip()
    if not text:
        return None
    if len(text) <= API_KEY_MASK_PREFIX + API_KEY_MASK_SUFFIX:
        return "*" * len(text)
    return (
        f"{text[:API_KEY_MASK_PREFIX]}{API_KEY_MASK_FILL}"
        f"{text[-API_KEY_MASK_SUFFIX:]}"
    )


def mask_base_url(url: str | None) -> str | None:
    """Mask a base URL: keep scheme/host, hide path, credentials and query."""
    if not url or not url.strip():
        return None
    text = url.strip()
    parts = urlsplit(text)
    if not parts.scheme or not parts.netloc:
        return mask_secret(text)
    netloc = parts.netloc
    if "@" in netloc:
        netloc = netloc.split("@", 1)[1]
    masked = f"{parts.scheme}://{netloc}"
    if parts.path and parts.path != "/":
        masked += "/***"
    return masked


def resolve_api_key(config: ModelConfig | None) -> str | None:
    """Read the plaintext key from the environment variable named by the config."""
    if config is None or not config.api_key_env:
        return None
    value = os.environ.get(config.api_key_env)
    if value is None:
        return None
    value = value.strip()
    return value or None


# --------------------------------------------------------------------------- #
# model configs
# --------------------------------------------------------------------------- #
def list_model_configs(db: Session) -> list[ModelConfig]:
    return list(db.scalars(select(ModelConfig).order_by(ModelConfig.id)).all())


def get_model_config(db: Session, model_id: int) -> ModelConfig:
    config = db.get(ModelConfig, model_id)
    if config is None:
        raise NotFoundError(f"model config {model_id} not found")
    return config


def model_payload(config: ModelConfig) -> dict[str, Any]:
    api_key = resolve_api_key(config)
    return {
        "id": config.id,
        "name": config.name,
        "provider": config.provider,
        "model": config.model,
        "base_url": config.base_url,
        "api_key_env": config.api_key_env,
        "api_key_masked": mask_secret(api_key),
        "enabled": bool(config.enabled),
        "configured": bool(config.enabled) and bool(api_key),
        "created_at": config.created_at,
    }


def create_model_config(db: Session, payload: Any) -> ModelConfig:
    existing = db.scalar(select(ModelConfig).where(ModelConfig.name == payload.name))
    if existing is not None:
        raise BadRequestError(f"模型名称已存在: {payload.name}")
    config = ModelConfig(
        name=payload.name,
        provider=payload.provider,
        model=payload.model,
        base_url=payload.base_url,
        api_key_env=payload.api_key_env,
        enabled=bool(payload.enabled),
    )
    db.add(config)
    db.commit()
    db.refresh(config)
    return config


def update_model_config(db: Session, model_id: int, payload: Any) -> ModelConfig:
    config = get_model_config(db, model_id)
    data = payload.model_dump(exclude_unset=True)
    for field in ("provider", "model", "base_url", "api_key_env", "enabled"):
        if field in data:
            setattr(config, field, data[field])
    db.commit()
    db.refresh(config)
    return config


def delete_model_config(db: Session, model_id: int) -> None:
    config = get_model_config(db, model_id)
    references = list(
        db.scalars(
            select(DistillTask.id)
            .where(DistillTask.model_config_id == model_id)
            .limit(10)
        ).all()
    )
    if references:
        raise BadRequestError(
            f"模型仍被 {len(references)} 个蒸馏任务引用（任务 {references[0]} 等），请先解绑后再删除"
        )
    db.delete(config)
    db.commit()


def test_model_config(db: Session, model_id: int) -> dict[str, Any]:
    """Probe an OpenAI-compatible endpoint; never raises, always returns a dict."""
    config = get_model_config(db, model_id)
    api_key = resolve_api_key(config)
    if not api_key:
        return {
            "ok": False,
            "latency_ms": None,
            "sample": "未配置 API Key",
            "error": None,
        }
    base_url = (config.base_url or "").strip()
    if not base_url:
        return {
            "ok": False,
            "latency_ms": None,
            "sample": "未配置 base_url",
            "error": "缺少 base_url",
        }
    return call_chat_completion(
        base_url=base_url,
        model=config.model,
        api_key=api_key,
        prompt="ping",
    )


# --------------------------------------------------------------------------- #
# generic OpenAI-compatible chat call
# --------------------------------------------------------------------------- #
def call_chat_completion(
    *,
    base_url: str,
    model: str,
    api_key: str,
    prompt: str,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    max_tokens: int = 16,
) -> dict[str, Any]:
    """POST a tiny chat completion request; every failure is captured."""
    url = base_url.rstrip("/") + CHAT_COMPLETIONS_PATH
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    started = time.perf_counter()
    try:
        import httpx

        response = httpx.post(url, json=body, headers=headers, timeout=timeout)
        latency_ms = int((time.perf_counter() - started) * 1000)
        if response.status_code >= 400:
            return {
                "ok": False,
                "latency_ms": latency_ms,
                "sample": f"HTTP {response.status_code}",
                "error": response.text[:300],
            }
        data = response.json()
        content = ""
        choices = data.get("choices") or [] if isinstance(data, dict) else []
        if choices:
            message = choices[0].get("message") or {}
            content = message.get("content") or ""
        return {
            "ok": True,
            "latency_ms": latency_ms,
            "sample": (content or "OK")[:200],
            "error": None,
        }
    except Exception as exc:  # noqa: BLE001 - the admin UI must never see a 500
        latency_ms = int((time.perf_counter() - started) * 1000)
        return {
            "ok": False,
            "latency_ms": latency_ms,
            "sample": "调用失败",
            "error": f"{type(exc).__name__}: {exc}"[:300],
        }


# --------------------------------------------------------------------------- #
# prompt versions
# --------------------------------------------------------------------------- #
def snippet(content: str | None, limit: int = PROMPT_SNIPPET_LIMIT) -> str:
    if not content:
        return ""
    return " ".join(content.split())[:limit]


def list_prompt_groups(db: Session) -> list[dict[str, Any]]:
    rows = list(
        db.scalars(
            select(PromptVersion).order_by(
                PromptVersion.name, PromptVersion.created_at, PromptVersion.id
            )
        ).all()
    )
    grouped: dict[str, list[PromptVersion]] = {}
    for row in rows:
        grouped.setdefault(row.name, []).append(row)
    groups: list[dict[str, Any]] = []
    for name, items in grouped.items():
        ordered = sorted(
            items,
            key=lambda row: (row.created_at or datetime.min, row.id),
            reverse=True,
        )
        latest = ordered[0]
        groups.append(
            {
                "name": name,
                "latest_version": latest.version,
                "version_count": len(items),
                "updated_at": latest.created_at,
                "versions": [
                    {
                        "id": row.id,
                        "version": row.version,
                        "created_at": row.created_at,
                        "preview": snippet(row.content),
                    }
                    for row in ordered
                ],
            }
        )
    groups.sort(key=lambda group: group["name"])
    return groups


def list_prompt_versions(db: Session, name: str) -> list[PromptVersion]:
    rows = list(
        db.scalars(
            select(PromptVersion)
            .where(PromptVersion.name == name)
            .order_by(PromptVersion.version.desc(), PromptVersion.id.desc())
        ).all()
    )
    if not rows:
        raise NotFoundError(f"prompt '{name}' not found")
    return rows


def create_prompt_version(db: Session, payload: Any) -> PromptVersion:
    existing = db.scalar(
        select(PromptVersion).where(
            PromptVersion.name == payload.name, PromptVersion.version == payload.version
        )
    )
    if existing is not None:
        raise BadRequestError(f"Prompt 版本已存在: {payload.name}@{payload.version}")
    row = PromptVersion(name=payload.name, version=payload.version, content=payload.content)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def delete_prompt_version(db: Session, prompt_id: int) -> None:
    row = db.get(PromptVersion, prompt_id)
    if row is None:
        raise NotFoundError(f"prompt version {prompt_id} not found")
    db.delete(row)
    db.commit()


def latest_prompt_content(db: Session, name: str) -> str:
    row = db.scalar(
        select(PromptVersion)
        .where(PromptVersion.name == name)
        .order_by(PromptVersion.created_at.desc(), PromptVersion.id.desc())
    )
    if row is None:
        raise NotFoundError(f"prompt '{name}' not found")
    return row.content


def format_options(options: Any) -> str:
    if isinstance(options, dict):
        return "\n".join(f"{key}. {value}" for key, value in options.items())
    if isinstance(options, list):
        lines: list[str] = []
        for index, item in enumerate(options):
            if isinstance(item, dict):
                label = item.get("label") or item.get("key") or chr(65 + index)
                text = item.get("text") or item.get("content") or ""
                lines.append(f"{label}. {text}")
            else:
                lines.append(f"{chr(65 + index)}. {item}")
        return "\n".join(lines)
    return str(options)


def build_prompt_preview(db: Session, name: str, qid: str) -> str:
    question = db.scalar(select(Question).where(Question.qid == qid))
    if question is None:
        raise NotFoundError(f"question '{qid}' not found")
    system_prompt = latest_prompt_content(db, name)
    parts: list[str] = [system_prompt.strip(), "", f"# 题目 ({question.qid})", question.stem or ""]
    if question.options_json:
        parts.extend(["", "## 选项", format_options(question.options_json)])
    if question.answer:
        parts.extend(["", "## 官方答案", question.answer])
    if question.explanation:
        parts.extend(["", "## 官方解析", question.explanation])
    return "\n".join(part for part in parts if part is not None)


def current_ai_base_url() -> str:
    """Base URL in effect: environment first, then the value stored via the UI."""
    return ai_credentials.get_base_url()


def current_ai_api_key() -> str:
    """API key in effect: environment first, then the decrypted stored key."""
    return ai_credentials.get_api_key()


def current_ai_model() -> str:
    return ai_credentials.get_model()


def resolve_runtime_model(db: Session) -> tuple[str, str, str | None]:
    """Pick the model used for a trial run: an enabled config first, then env."""
    configs = list(
        db.scalars(
            select(ModelConfig)
            .where(ModelConfig.enabled.is_(True))
            .order_by(ModelConfig.id)
        ).all()
    )
    for config in configs:
        api_key = resolve_api_key(config)
        base_url = (config.base_url or "").strip()
        if api_key and base_url:
            return base_url, config.model, api_key
    return current_ai_base_url(), current_ai_model(), (current_ai_api_key() or None)


def preview_prompt(db: Session, name: str, qid: str) -> dict[str, Any]:
    prompt_text = build_prompt_preview(db, name, qid)
    base_url, model_name, api_key = resolve_runtime_model(db)
    if not api_key or not base_url:
        return {
            "ok": False,
            "sample": prompt_text[:PROMPT_PREVIEW_LIMIT],
            "model_called": False,
            "latency_ms": None,
            "error": None,
        }
    result = call_chat_completion(
        base_url=base_url,
        model=model_name,
        api_key=api_key,
        prompt=prompt_text,
    )
    return {
        "ok": bool(result["ok"]),
        "sample": result["sample"],
        "model_called": True,
        "latency_ms": result["latency_ms"],
        "error": result.get("error"),
    }


# --------------------------------------------------------------------------- #
# system logs
# --------------------------------------------------------------------------- #
def normalize_levels(level: str | None) -> list[str]:
    if not level:
        return []
    tokens = [item.strip().upper() for item in level.split(",") if item.strip()]
    return [item for item in tokens if item in LOG_LEVELS]


def list_system_logs(
    db: Session,
    level: str | None = None,
    q: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    raw_level = (level or "").strip()
    levels = normalize_levels(raw_level)
    if raw_level and not levels:
        return {"items": [], "total": 0}

    stmt = select(SystemLog)
    count_stmt = select(func.count()).select_from(SystemLog)
    if levels:
        stmt = stmt.where(SystemLog.level.in_(levels))
        count_stmt = count_stmt.where(SystemLog.level.in_(levels))
    keyword = (q or "").strip()
    if keyword:
        pattern = f"%{keyword}%"
        stmt = stmt.where(SystemLog.message.ilike(pattern))
        count_stmt = count_stmt.where(SystemLog.message.ilike(pattern))

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(SystemLog.created_at.desc(), SystemLog.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    items = [
        {
            "id": row.id,
            "level": row.level,
            "message": row.message,
            "context": row.context_json,
            "created_at": row.created_at,
        }
        for row in rows
    ]
    return {"items": items, "total": total}


def summarize_system_logs(db: Session, days: int = 7) -> dict[str, Any]:
    level_rows = list(
        db.execute(select(SystemLog.level, func.count()).group_by(SystemLog.level)).all()
    )
    levels = {name: 0 for name in LOG_LEVELS}
    total = 0
    for level, count in level_rows:
        levels[str(level)] = int(count)
        total += int(count)

    day_rows = list(
        db.execute(
            select(func.date(SystemLog.created_at), func.count())
            .group_by(func.date(SystemLog.created_at))
            .order_by(func.date(SystemLog.created_at))
        ).all()
    )
    counts_by_day = {str(day): int(count) for day, count in day_rows if day}
    today = datetime.now(timezone.utc).date()
    daily = [
        {
            "date": (today - timedelta(days=offset)).isoformat(),
            "count": counts_by_day.get((today - timedelta(days=offset)).isoformat(), 0),
        }
        for offset in range(days - 1, -1, -1)
    ]
    return {"levels": levels, "daily": daily, "total": total}


# --------------------------------------------------------------------------- #
# settings
# --------------------------------------------------------------------------- #
def build_settings_payload(db: Session) -> dict[str, Any]:
    db_path = Path(settings.db_path)
    try:
        db_size = db_path.stat().st_size if db_path.exists() else 0
    except OSError:
        db_size = 0
    ai_base_url = current_ai_base_url()
    ai_api_key = current_ai_api_key()
    return {
        "db_path": str(db_path),
        "db_size_bytes": int(db_size),
        "question_count": int(db.scalar(select(func.count()).select_from(Question)) or 0),
        "paper_count": int(db.scalar(select(func.count()).select_from(ExamPaper)) or 0),
        "knowledge_card_count": int(
            db.scalar(select(func.count()).select_from(KnowledgeCard)) or 0
        ),
        "user_count": int(db.scalar(select(func.count()).select_from(User)) or 0),
        "distill_pending": int(
            db.scalar(
                select(func.count())
                .select_from(DistillTask)
                .where(DistillTask.status == "pending")
            )
            or 0
        ),
        "ai_base_url_masked": mask_base_url(ai_base_url),
        "ai_base_url": ai_base_url or None,
        "ai_model": current_ai_model(),
        "ai_enabled": bool(ai_base_url) and bool(ai_api_key),
        "ai_api_key_masked": ai_credentials.mask_secret(ai_api_key),
        "ai_key_source": ai_credentials.key_source(),
        "allow_admin_self_register": bool(settings.allow_admin_self_register),
        "github_staging_path": str(settings.github_staging_path),
        "data_dir": str(DATA_DIR),
        "note": SETTINGS_NOTE,
    }


def update_settings(db: Session, payload: Any, *, updated_by: int | None = None) -> dict[str, Any]:
    """Persist the editable settings and return the refreshed summary.

    AI credentials are stored in the database (the key encrypted); values from
    the environment still win at runtime and are reported via
    `ai_key_source`.
    """
    data = payload.model_dump(exclude_unset=True)
    if data.get("allow_admin_self_register") is not None:
        object.__setattr__(
            settings, "allow_admin_self_register", bool(data["allow_admin_self_register"])
        )
    ai_changed = any(
        key in data for key in ("ai_base_url", "ai_model", "ai_api_key", "clear_ai_api_key")
    )
    if ai_changed:
        ai_credentials.store(
            db,
            base_url=data.get("ai_base_url"),
            model=data.get("ai_model"),
            api_key=data.get("ai_api_key"),
            clear_api_key=bool(data.get("clear_ai_api_key")),
            updated_by=updated_by,
        )
    result = build_settings_payload(db)
    result["note"] = SETTINGS_NOTE
    return result
