"""The end-to-end server must only ever recreate its own throwaway database and must never
inherit development secrets or a working AI provider."""

from __future__ import annotations

import pytest

from app.scripts import e2e_server


class TestDatabase:
    def test_derived_from_the_test_database_server(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("E2E_DATABASE_URL", raising=False)
        monkeypatch.setenv(
            "TEST_DATABASE_URL", "postgresql+asyncpg://postgres:pw@localhost:5433/voltline_test"
        )
        url = e2e_server.e2e_database_url()
        assert url == "postgresql+asyncpg://postgres:pw@localhost:5433/voltline_e2e"
        assert e2e_server.maintenance_url(url).endswith("@localhost:5433/postgres")

    @pytest.mark.parametrize("name", ["voltline", "voltline_test", "neondb", "x_e2e; DROP"])
    def test_refuses_other_databases(self, name: str) -> None:
        with pytest.raises(SystemExit, match="_e2e"):
            e2e_server.check_safe(f"postgresql://u:p@localhost/{name}")

    def test_refuses_production(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("APP_ENV", "production")
        with pytest.raises(SystemExit, match="production"):
            e2e_server.check_safe("postgresql://u:p@localhost/voltline_e2e")


class TestServerEnvironment:
    def test_ignores_the_env_file_and_development_secrets(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("DATABASE_URL_MIGRATIONS", "postgresql://u:p@neon.example/db")
        monkeypatch.setenv("ANTHROPIC_API_KEY", "real-key")
        env = e2e_server.server_environment("postgresql://u:p@localhost/voltline_e2e", "pw-123456")
        assert env["VOLTLINE_ENV_FILE"] == "none"
        assert "DATABASE_URL_MIGRATIONS" not in env
        assert env["ANTHROPIC_API_KEY"] != "real-key"
        assert env["ANTHROPIC_BASE_URL"] == e2e_server.UNREACHABLE_AI
        assert env["DATABASE_URL"] == "postgresql+asyncpg://u:p@localhost/voltline_e2e"
        assert env["APP_ENV"] == "test"
