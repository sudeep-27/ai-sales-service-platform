"""Application settings loaded from environment variables (and an optional .env file).

All configuration lives here. Nothing else reads `os.environ` directly.
"""

from __future__ import annotations

import os
from enum import StrEnum
from functools import lru_cache
from typing import Annotated, Literal, Self
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "db"}


def normalize_database_url(url: str) -> str:
    """Return a SQLAlchemy URL that uses the asyncpg driver.

    Hosting providers (Render, Neon, Supabase) hand out URLs such as
    ``postgres://user:pass@host/db?sslmode=require``. asyncpg needs the
    ``postgresql+asyncpg`` scheme and spells the TLS option ``ssl`` instead of
    ``sslmode``; libpq-only options like ``channel_binding`` are not understood.
    """
    parts = urlsplit(url.strip())
    scheme = parts.scheme
    if scheme in {"postgres", "postgresql", "postgresql+psycopg", "postgresql+psycopg2"}:
        scheme = "postgresql+asyncpg"
    if scheme != "postgresql+asyncpg":
        raise ValueError(f"Unsupported database URL scheme '{parts.scheme}'; expected PostgreSQL")

    query: list[tuple[str, str]] = []
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        if key == "sslmode":
            query.append(("ssl", value))
        elif key == "channel_binding":
            continue
        else:
            query.append((key, value))

    return urlunsplit((scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def settings_env_file() -> str | None:
    name = os.environ.get("VOLTLINE_ENV_FILE", ".env").strip()
    return None if name.lower() == "none" else name


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # VOLTLINE_ENV_FILE=none ignores apps/api/.env (the end-to-end test server sets every
        # value itself, so nothing from the development .env, such as the Neon URL, leaks in).
        env_file=settings_env_file(),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Voltline API"
    app_env: Environment = Environment.DEVELOPMENT
    app_version: str = "0.1.0"

    database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/voltline",
        description="Async SQLAlchemy URL; provider URLs (postgres://...) are normalised.",
    )
    database_url_migrations: str | None = Field(
        default=None,
        description="Optional direct (non-pooled) URL for Alembic. Falls back to database_url.",
    )
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=5, ge=0, le=50)
    db_echo: bool = False

    cors_allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )

    log_level: str = "INFO"
    log_json: bool = False

    # --- tenancy (single organisation in the MVP; see ADR-004)
    default_organization_slug: str = "voltline"

    # --- sessions (server-side, opaque token in an httpOnly cookie; see ADR-020)
    session_cookie_name: str = "vl_session"
    session_cookie_secure: bool | None = Field(
        default=None,
        description="Defaults to True in production, False elsewhere (http://localhost).",
    )
    session_absolute_ttl_hours: int = Field(default=14 * 24, ge=1)
    session_idle_ttl_hours: int = Field(default=72, ge=1)

    # --- passwords (argon2id; parameters are tunable so tests can run fast)
    argon2_time_cost: int = Field(default=3, ge=1)
    argon2_memory_cost_kib: int = Field(default=65536, ge=8)
    argon2_parallelism: int = Field(default=1, ge=1)
    password_reset_ttl_minutes: int = Field(default=30, ge=5, le=24 * 60)

    # --- rate limiting (in-process; see SECURITY.md residual risks)
    rate_limit_enabled: bool = True
    login_attempts_per_window: int = Field(default=5, ge=1)
    login_window_seconds: int = Field(default=900, ge=1)

    frontend_base_url: str = "http://localhost:3000"

    # --- AI (optional; without a provider, AI features use their rule-based fallbacks)
    llm_provider: Literal["none", "anthropic", "gemini"] = "none"
    anthropic_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    llm_model: str = Field(
        default="claude-haiku-5-5",
        description="Must support forcing a tool call (Haiku does; see ADR-033).",
    )
    anthropic_base_url: str = Field(
        default="https://api.anthropic.com",
        description="Messages API host. Changed only by the end-to-end tests, which point it "
        "at an address that never answers to prove AI failure does not block workflows.",
    )
    gemini_base_url: str = Field(
        default="https://generativelanguage.googleapis.com",
        description="Google Gemini API host.",
    )
    llm_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    #: Tokens per organisation per calendar month across AI features; beyond it, fallbacks.
    llm_monthly_token_budget: int = Field(default=200_000, ge=0)

    # --- sales assistant (docs/AI_DESIGN.md §B; without a provider it runs in search mode)
    assistant_ai_enabled: bool = True
    assistant_call_timeout_seconds: float = Field(default=20.0, gt=0, le=60)
    assistant_total_timeout_seconds: float = Field(default=45.0, gt=0, le=120)
    assistant_max_tool_rounds: int = Field(default=5, ge=1, le=10)
    assistant_max_output_tokens: int = Field(default=800, ge=100, le=4000)
    assistant_messages_per_window: int = Field(default=20, ge=1)
    assistant_window_seconds: int = Field(default=600, ge=1)
    assistant_max_messages_per_conversation: int = Field(default=50, ge=1)
    assistant_action_ttl_minutes: int = Field(default=30, ge=1, le=24 * 60)

    @field_validator("database_url", "database_url_migrations", mode="after")
    @classmethod
    def _normalize_db_url(cls, value: str | None) -> str | None:
        return normalize_database_url(value) if value else value

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("log_level", mode="after")
    @classmethod
    def _upper_log_level(cls, value: str) -> str:
        level = value.upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError(f"Invalid log level '{value}'")
        return level

    @model_validator(mode="after")
    def _check_production_safety(self) -> Self:
        if self.app_env is Environment.PRODUCTION:
            host = urlsplit(self.database_url).hostname or ""
            if host in _LOCAL_HOSTS:
                raise ValueError("Production DATABASE_URL must not point at a local database")
            if any(o == "*" or o.startswith("http://") for o in self.cors_allowed_origins):
                raise ValueError("Production CORS origins must be explicit https:// origins")
            if self.db_echo:
                raise ValueError("DB_ECHO must be disabled in production (it logs query data)")
            if self.session_cookie_secure is False:
                raise ValueError("SESSION_COOKIE_SECURE cannot be disabled in production")
            if self.argon2_memory_cost_kib < 19456 or self.argon2_time_cost < 2:
                raise ValueError(
                    "Argon2 parameters are below the OWASP minimum (19 MiB, t=2) for production"
                )
            if not self.rate_limit_enabled:
                raise ValueError("Rate limiting cannot be disabled in production")
            if not self.anthropic_base_url.startswith("https://"):
                raise ValueError("ANTHROPIC_BASE_URL must use https:// in production")
            if not self.gemini_base_url.startswith("https://"):
                raise ValueError("GEMINI_BASE_URL must use https:// in production")
        if self.llm_provider == "anthropic" and not self.has_llm_key:
            raise ValueError("LLM_PROVIDER=anthropic needs ANTHROPIC_API_KEY")
        if self.llm_provider == "gemini" and not self.has_llm_key:
            raise ValueError("LLM_PROVIDER=gemini needs GEMINI_API_KEY")
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env is Environment.PRODUCTION

    @property
    def cookie_secure(self) -> bool:
        if self.session_cookie_secure is None:
            return self.is_production
        return self.session_cookie_secure

    @property
    def allowed_origins(self) -> set[str]:
        """Origins allowed to make state-changing requests (CSRF origin check)."""
        return {o.rstrip("/") for o in [*self.cors_allowed_origins, self.frontend_base_url]}

    @property
    def has_llm_key(self) -> bool:
        key = self.gemini_api_key if self.llm_provider == "gemini" else self.anthropic_api_key
        return bool(key and key.get_secret_value().strip())

    @property
    def migrations_url(self) -> str:
        return self.database_url_migrations or self.database_url


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance. Tests override via environment + `get_settings.cache_clear()`."""
    return Settings()
