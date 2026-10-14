"""Shared fixtures.

Database tests run against a real PostgreSQL database (never SQLite): set
TEST_DATABASE_URL, default postgresql+asyncpg://postgres:postgres@localhost:5432/voltline_test.
The schema is migrated to head once per test session.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Environment, Settings
from app.main import create_app

API_ROOT = Path(__file__).resolve().parents[1]
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5432/voltline_test",
)
UNREACHABLE_DATABASE_URL = "postgresql+asyncpg://nobody:nothing@127.0.0.1:1/nowhere"


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "app_env": Environment.TEST,
        "database_url": TEST_DATABASE_URL,
        "log_json": False,
        "log_level": "WARNING",
        "cors_allowed_origins": ["http://localhost:3000"],
    }
    values.update(overrides)
    return Settings.model_validate(values)


@pytest.fixture(scope="session")
def migrated_database() -> Iterator[str]:
    """Upgrade the test database to the latest migration once per session.

    Runs Alembic in a subprocess: its async env calls `asyncio.run`, which must not
    happen inside pytest-asyncio's event loop.
    """
    env = {**os.environ, "DATABASE_URL": TEST_DATABASE_URL, "APP_ENV": "test"}
    env.pop("DATABASE_URL_MIGRATIONS", None)
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell, no user input
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=API_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        pytest.fail(
            "Could not migrate the test database. Is PostgreSQL running and does "
            f"{TEST_DATABASE_URL.rsplit('/', 1)[-1]!r} exist?\n{result.stderr}",
            pytrace=False,
        )
    yield TEST_DATABASE_URL


@pytest.fixture
def settings() -> Settings:
    return make_settings()


async def _client_for(settings: Settings) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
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
