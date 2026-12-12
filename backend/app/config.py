"""Runtime configuration for the Xingce AI backend.

Environment variables are the only source of configuration so the same image
can run locally and in Docker Compose. Constants are kept for compatibility;
`settings` is the object application services should import.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_JWT_SECRET = "dev-only-change-me"
DATA_DIR = Path(os.getenv("XINGCE_DATA_DIR", str(BASE_DIR / "data"))).resolve()
DB_PATH = Path(os.getenv("XINGCE_DB_PATH", str(DATA_DIR / "xingce.db"))).resolve()
SOURCE_PATH = Path(
    os.getenv("XINGCE_SOURCE_PATH")
    or os.getenv("XINGCE_SOURCE_REPO")
    or os.getenv("SOURCE_PATH")
    or str(BASE_DIR.parent / "data" / "source" / "xingcezhenti")
).resolve()

# XINGCE_* names take precedence; the plain names are accepted as fallbacks
# for docker-compose and conventional CI environments.
DATABASE_URL = os.getenv("XINGCE_DATABASE_URL") or os.getenv("DATABASE_URL") or f"sqlite:///{DB_PATH}"
SYNC_SOURCE_REPO = os.getenv("XINGCE_SOURCE_REPO", "")
SYNC_UPSTREAM_REPO = os.getenv("XINGCE_UPSTREAM_REPO", "")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "")
AUTO_SYNC_ENABLED = os.getenv("XINGCE_AUTO_SYNC_ENABLED", "false").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _jwt_secret_default() -> str:
    """Resolve the JWT signing secret from the environment.

    XINGCE_JWT_SECRET is the explicit name; legacy SECRET_KEY variables remain
    accepted so existing deployments do not break on upgrade.
    """
    return (
        os.getenv("XINGCE_JWT_SECRET")
        or os.getenv("XINGCE_SECRET_KEY")
        or os.getenv("SECRET_KEY")
        or DEFAULT_JWT_SECRET
    )


def _env_csv(name: str, default: list[str]) -> list[str]:
    value = os.getenv(name)
    if value is None:
        return list(default)
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    secret_key: str = field(default_factory=_jwt_secret_default)
    jwt_secret: str = field(default_factory=_jwt_secret_default)
    envelope_enabled: bool = field(
        default_factory=lambda: _env_bool("XINGCE_ENVELOPE_ENABLED", False)
    )
    rate_limit_enabled: bool = field(
        default_factory=lambda: _env_bool("XINGCE_RATE_LIMIT_ENABLED", True)
    )
    access_token_expire_minutes: int = field(
        default_factory=lambda: int(os.getenv("XINGCE_ACCESS_TOKEN_EXPIRE_MINUTES", "60"))
    )
    refresh_token_expire_minutes: int = field(
        default_factory=lambda: int(os.getenv("XINGCE_REFRESH_TOKEN_EXPIRE_MINUTES", "10080"))
    )
    login_rate_limit_per_minute: int = field(
        default_factory=lambda: int(os.getenv("XINGCE_LOGIN_RATE_LIMIT_PER_MINUTE", "10"))
    )
    ai_rate_limit_per_minute: int = field(
        default_factory=lambda: int(os.getenv("XINGCE_AI_RATE_LIMIT_PER_MINUTE", "30"))
    )
    jwt_algorithm: str = field(
        default_factory=lambda: os.getenv("XINGCE_JWT_ALGORITHM", "HS256")
    )
    database_url: str = field(default_factory=lambda: DATABASE_URL)
    source_path: Path = field(default_factory=lambda: SOURCE_PATH)
    cors_origins: list[str] = field(
        default_factory=lambda: _env_csv("XINGCE_CORS_ORIGINS", ["*"])
    )
    auto_import_on_startup: bool = field(
        default_factory=lambda: _env_bool("XINGCE_AUTO_IMPORT_ON_STARTUP", False)
    )
    ai_base_url: str = field(
        default_factory=lambda: os.getenv("XINGCE_AI_BASE_URL")
        or os.getenv("OPENAI_BASE_URL")
        or ""
    )
    ai_api_key: str = field(
        default_factory=lambda: os.getenv("XINGCE_AI_API_KEY")
        or os.getenv("OPENAI_API_KEY")
        or ""
    )
    ai_model: str = field(
        default_factory=lambda: os.getenv("XINGCE_AI_MODEL")
        or os.getenv("OPENAI_MODEL")
        or "gpt-4o-mini"
    )
    ai_timeout_seconds: int = field(
        default_factory=lambda: int(os.getenv("XINGCE_AI_TIMEOUT_SECONDS", "30"))
    )
    github_staging_path: Path = field(
        default_factory=lambda: Path(
            os.getenv("XINGCE_GITHUB_STAGING_PATH", str(DATA_DIR / "staging"))
        ).resolve()
    )
    admin_email: str = field(
        default_factory=lambda: os.getenv("XINGCE_ADMIN_EMAIL", "").strip()
    )
    admin_password: str = field(
        default_factory=lambda: os.getenv("XINGCE_ADMIN_PASSWORD", "")
    )
    allow_admin_self_register: bool = field(
        default_factory=lambda: _env_bool("XINGCE_ALLOW_ADMIN_SELF_REGISTER", False)
    )
    # In-process per-repository scheduled sync (定时同步). Off by default so
    # tests and read-only deployments never start background network work.
    auto_sync_enabled: bool = field(
        default_factory=lambda: _env_bool("XINGCE_AUTO_SYNC_ENABLED", AUTO_SYNC_ENABLED)
    )
    auto_sync_tick_seconds: int = field(
        default_factory=lambda: int(os.getenv("XINGCE_AUTO_SYNC_TICK_SECONDS", "60"))
    )

    @property
    def ai_enabled(self) -> bool:
        """Remote model calls require an explicit OpenAI-compatible endpoint + key."""
        return bool(self.ai_base_url) and bool(self.ai_api_key)

    @property
    def db_path(self) -> Path:
        return DB_PATH


settings = Settings()

if settings.jwt_secret == DEFAULT_JWT_SECRET:
    logging.getLogger("xingce.config").warning(
        "XINGCE_JWT_SECRET is unset; using the development default. "
        "Set a unique secret before deploying to production."
    )

CORS_ORIGINS = settings.cors_origins
