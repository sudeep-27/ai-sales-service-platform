from __future__ import annotations

from typing import ClassVar

import pytest
from pydantic import ValidationError

from app.core.config import Environment, Settings, normalize_database_url, settings_env_file


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            "postgres://u:p@host:5432/db",
            "postgresql+asyncpg://u:p@host:5432/db",
        ),
        (
            "postgresql://u:p@host/db?sslmode=require&channel_binding=require",
            "postgresql+asyncpg://u:p@host/db?ssl=require",
        ),
        (
            "postgresql+asyncpg://u:p@localhost/db",
            "postgresql+asyncpg://u:p@localhost/db",
        ),
    ],
)
def test_normalize_database_url(raw: str, expected: str) -> None:
    assert normalize_database_url(raw) == expected


def test_normalize_database_url_rejects_other_engines() -> None:
    with pytest.raises(ValueError, match="Unsupported database URL scheme"):
        normalize_database_url("mysql://u:p@host/db")


def test_cors_origins_parsed_from_comma_separated_string() -> None:
    settings = Settings.model_validate(
        {"cors_allowed_origins": "https://a.example.com, https://b.example.com/"}
    )
    assert settings.cors_allowed_origins == ["https://a.example.com", "https://b.example.com"]


def test_migrations_url_falls_back_to_database_url() -> None:
    settings = Settings.model_validate({"database_url": "postgres://u:p@h/db"})
    assert settings.migrations_url == "postgresql+asyncpg://u:p@h/db"


def test_invalid_log_level_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings.model_validate({"log_level": "LOUD"})


class TestProductionSafety:
    base: ClassVar[dict[str, object]] = {
        "app_env": Environment.PRODUCTION,
        "database_url": "postgresql://u:p@db.example.com/prod",
        "cors_allowed_origins": "https://app.example.com",
    }

    def test_valid_production_settings(self) -> None:
        settings = Settings.model_validate(self.base)
        assert settings.is_production

    def test_rejects_local_database(self) -> None:
        with pytest.raises(ValidationError, match="local database"):
            Settings.model_validate({**self.base, "database_url": "postgres://u:p@localhost/db"})

    @pytest.mark.parametrize("origin", ["*", "http://app.example.com"])
    def test_rejects_insecure_cors(self, origin: str) -> None:
        with pytest.raises(ValidationError, match="CORS"):
            Settings.model_validate({**self.base, "cors_allowed_origins": origin})

    def test_rejects_sql_echo(self) -> None:
        with pytest.raises(ValidationError, match="DB_ECHO"):
            Settings.model_validate({**self.base, "db_echo": True})

    def test_rejects_plain_http_ai_provider(self) -> None:
        with pytest.raises(ValidationError, match="ANTHROPIC_BASE_URL"):
            Settings.model_validate({**self.base, "anthropic_base_url": "http://127.0.0.1:9"})


class TestEnvFile:
    def test_reads_apps_api_env_by_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("VOLTLINE_ENV_FILE", raising=False)
        assert settings_env_file() == ".env"

    @pytest.mark.parametrize("value", ["none", "None", " NONE "])
    def test_none_ignores_the_env_file(self, monkeypatch: pytest.MonkeyPatch, value: str) -> None:
        monkeypatch.setenv("VOLTLINE_ENV_FILE", value)
        assert settings_env_file() is None
