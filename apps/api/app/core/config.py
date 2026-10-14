"""Application settings loaded from environment variables (and an optional .env file).

All configuration lives here. Nothing else reads `os.environ` directly.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from typing import Annotated, Self
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import Field, field_validator, model_validator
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


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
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
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env is Environment.PRODUCTION

    @property
    def migrations_url(self) -> str:
        return self.database_url_migrations or self.database_url


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance. Tests override via environment + `get_settings.cache_clear()`."""
    return Settings()
