"""Shared fixtures.

Database tests run against a real PostgreSQL database (never SQLite): set
TEST_DATABASE_URL (environment or apps/api/.env), default
postgresql+asyncpg://postgres:postgres@localhost:5432/voltline_test.
The schema is migrated to head once per session; every DB test starts from empty tables.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from dotenv import dotenv_values
from httpx import ASGITransport, AsyncClient

from app.core.config import Environment, Settings
from app.main import create_app

API_ROOT = Path(__file__).resolve().parents[1]
# Environment variable wins (CI); otherwise read apps/api/.env (local development).
TEST_DATABASE_URL = (
    os.environ.get("TEST_DATABASE_URL")
    or dotenv_values(API_ROOT / ".env").get("TEST_DATABASE_URL")
    or "postgresql+asyncpg://postgres:postgres@localhost:5432/voltline_test"
)
MIGRATION_TIMEOUT_SECONDS = 300
UNREACHABLE_DATABASE_URL = "postgresql+asyncpg://nobody:nothing@127.0.0.1:1/nowhere"
#: Header the frontend sends on every request (CSRF defence); test clients send it too.
CSRF_HEADERS = {"X-Requested-With": "fetch"}


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "app_env": Environment.TEST,
        "database_url": TEST_DATABASE_URL,
        "log_json": False,
        "log_level": "WARNING",
        "cors_allowed_origins": ["http://localhost:3000"],
        # Cheap hashing keeps the suite fast; production values are enforced by Settings.
        "argon2_time_cost": 1,
        "argon2_memory_cost_kib": 8,
        "argon2_parallelism": 1,
        "login_attempts_per_window": 1000,
        # tests never call a real AI provider, whatever apps/api/.env says
        "llm_provider": "none",
    }
    values.update(overrides)
    return Settings.model_validate(values)


@pytest.fixture(scope="session")
def migrated_database() -> str:
    """Upgrade the test database to the latest migration once per session.

    Runs Alembic in a subprocess: its async env calls `asyncio.run`, which must not
    happen inside pytest-asyncio's event loop.
    """
    # DB tests TRUNCATE every table. Refuse anything that does not look like a test database
    # so a mis-set TEST_DATABASE_URL can never wipe development or production data.
    database_name = urlsplit(TEST_DATABASE_URL).path.lstrip("/")
    if "test" not in database_name.lower():
        pytest.exit(
            f"Refusing to run DB tests against '{database_name}': the TEST_DATABASE_URL "
            "database name must contain 'test'.",
            returncode=2,
        )
    # Environment variables beat apps/api/.env, so setting DATABASE_URL_MIGRATIONS here
    # (rather than removing it) stops a migrations URL in .env from pointing Alembic at the
    # development database: this subprocess can only ever migrate the test database.
    env = {
        **os.environ,
        "DATABASE_URL": TEST_DATABASE_URL,
        "DATABASE_URL_MIGRATIONS": TEST_DATABASE_URL,
        "APP_ENV": "test",
    }
    try:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=API_ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=MIGRATION_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        output = exc.stderr or ""
        if isinstance(output, bytes):
            output = output.decode(errors="replace")
        pytest.fail(
            f"Migrating the test database took longer than {MIGRATION_TIMEOUT_SECONDS}s. "
            "Another connection may be holding a lock on it (a stuck test run or an open "
            f"SQL console).\n{output}",
            pytrace=False,
        )
    if result.returncode != 0:
        pytest.fail(
            "Could not migrate the test database. Is PostgreSQL running and does "
            f"{TEST_DATABASE_URL.rsplit('/', 1)[-1]!r} exist?\n{result.stderr}",
            pytrace=False,
        )
    return TEST_DATABASE_URL


@pytest.fixture
def settings() -> Settings:
    return make_settings()


async def _client_for(settings: Settings) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(
        transport=transport, base_url="http://testserver", headers=CSRF_HEADERS
    ) as client:
        yield client
    await app.state.db.dispose()


@pytest.fixture
async def client(settings: Settings) -> AsyncIterator[AsyncClient]:
    """Client whose database is configured but not necessarily migrated."""
    async for c in _client_for(settings):
        yield c


@pytest.fixture
async def db_client(migrated_database: str) -> AsyncIterator[AsyncClient]:
    """Client backed by the migrated test database."""
    async for c in _client_for(make_settings(database_url=migrated_database)):
        yield c


@pytest.fixture
async def offline_client() -> AsyncIterator[AsyncClient]:
    """Client whose database is unreachable — for failure-path tests."""
    async for c in _client_for(make_settings(database_url=UNREACHABLE_DATABASE_URL)):
        yield c


# Authenticated, data-backed fixtures (imported so pytest registers them).
from tests.fixtures import make_world, world  # noqa: E402, F401
