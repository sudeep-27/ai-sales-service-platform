"""Start the API for the Playwright end-to-end tests (apps/web/e2e), on its own database.

    E2E_PASSWORD='...' uv run python -m app.scripts.e2e_server     # started by `pnpm e2e`

Every run starts from a clean slate and never touches development or demo data:

1. The database is ``voltline_e2e`` on the same PostgreSQL server as TEST_DATABASE_URL
   (or E2E_DATABASE_URL); the script refuses any database whose name does not end in
   ``_e2e``. It is dropped and created again.
2. Migrations run, then the seed script (demo users with E2E_PASSWORD, catalogue, stock,
   knowledge documents).
3. The API serves on http://127.0.0.1:8001 with settings chosen here only: apps/api/.env is
   ignored (VOLTLINE_ENV_FILE=none), so the Neon URL or a real AI key can never be used.
   The AI provider points at an address that refuses connections, so every AI feature
   exercises its fallback (AI failure must never block a workflow).

Not for production: it refuses APP_ENV=production like the seed script.
"""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from dotenv import dotenv_values
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import normalize_database_url

API_ROOT = Path(__file__).resolve().parents[2]
PORT = 8001
WEB_ORIGIN = "http://localhost:3001"
#: Nothing listens on the discard port: connections are refused at once.
UNREACHABLE_AI = "http://127.0.0.1:9"


def e2e_database_url() -> str:
    explicit = os.environ.get("E2E_DATABASE_URL")
    if explicit:
        return explicit
    test_url = os.environ.get("TEST_DATABASE_URL") or dotenv_values(API_ROOT / ".env").get(
        "TEST_DATABASE_URL"
    )
    if not test_url:
        sys.exit("Set TEST_DATABASE_URL (or E2E_DATABASE_URL) to your local PostgreSQL first.")
    parts = urlsplit(test_url)
    return urlunsplit((parts.scheme, parts.netloc, "/voltline_e2e", parts.query, ""))


def database_name(url: str) -> str:
    return urlsplit(url).path.lstrip("/")


def check_safe(url: str) -> None:
    name = database_name(url)
    if not re.fullmatch(r"[a-z0-9_]+_e2e", name):
        sys.exit(f"Refusing to recreate '{name}': the end-to-end database name must end in _e2e.")
    if os.environ.get("APP_ENV", "").lower() == "production":
        sys.exit("Refusing to run the end-to-end server with APP_ENV=production.")


def maintenance_url(url: str) -> str:
    """The same server, database ``postgres`` (to drop and create the test database)."""
    parts = urlsplit(normalize_database_url(url))
    return urlunsplit((parts.scheme, parts.netloc, "/postgres", parts.query, ""))


async def recreate_database(url: str) -> None:
    name = database_name(url)
    engine = create_async_engine(maintenance_url(url), isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as connection:
            # the name is checked by check_safe (letters, digits, "_e2e" suffix)
            await connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            await connection.execute(text(f'CREATE DATABASE "{name}"'))
    finally:
        await engine.dispose()


def server_environment(url: str, password: str) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper()
        not in {
            "DATABASE_URL_MIGRATIONS",
            "ANTHROPIC_API_KEY",
            "GEMINI_API_KEY",
            "GEMINI_BASE_URL",
            "LLM_PROVIDER",
        }
    }
    env.update(
        {
            "VOLTLINE_ENV_FILE": "none",
            "APP_ENV": "test",
            "DATABASE_URL": normalize_database_url(url),
            "FRONTEND_BASE_URL": WEB_ORIGIN,
            "CORS_ALLOWED_ORIGINS": WEB_ORIGIN,
            "LOG_LEVEL": "WARNING",
            # Many sign-ins from one address during a run; still limited, never disabled.
            "LOGIN_ATTEMPTS_PER_WINDOW": "500",
            "ASSISTANT_MESSAGES_PER_WINDOW": "200",
            # A provider that is configured but unreachable: every AI call fails quickly.
            "LLM_PROVIDER": "anthropic",
            "ANTHROPIC_API_KEY": "e2e-unreachable-provider",
            "ANTHROPIC_BASE_URL": UNREACHABLE_AI,
            "LLM_TIMEOUT_SECONDS": "2",
            "ASSISTANT_CALL_TIMEOUT_SECONDS": "2",
            "SEED_DEMO_PASSWORD": password,
        }
    )
    return env


def run(step: str, args: list[str], env: dict[str, str]) -> None:
    print(f"[e2e] {step}...", flush=True)
    result = subprocess.run(args, cwd=API_ROOT, env=env, check=False)  # noqa: S603
    if result.returncode != 0:
        sys.exit(f"[e2e] {step} failed (exit code {result.returncode}).")


def main() -> int:
    password = os.environ.get("E2E_PASSWORD", "")
    if not password:
        sys.exit("Set E2E_PASSWORD (pnpm e2e sets it for you).")
    url = e2e_database_url()
    check_safe(url)
    print(f"[e2e] Recreating database '{database_name(url)}'...", flush=True)
    asyncio.run(recreate_database(url))
    env = server_environment(url, password)
    run("Migrating", [sys.executable, "-m", "alembic", "upgrade", "head"], env)
    run("Seeding demo data", [sys.executable, "-m", "app.scripts.seed"], env)
    print(f"[e2e] API on http://127.0.0.1:{PORT}", flush=True)
    server = subprocess.Popen(  # noqa: S603
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:create_app",
            "--factory",
            "--host",
            "127.0.0.1",
            "--port",
            str(PORT),
        ],
        cwd=API_ROOT,
        env=env,
    )
    try:
        return server.wait()
    except KeyboardInterrupt:
        server.terminate()
        return server.wait()


if __name__ == "__main__":
    raise SystemExit(main())
