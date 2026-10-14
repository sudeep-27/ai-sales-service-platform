"""Health checks: liveness (process up) and readiness (database reachable, schema at head)."""

from __future__ import annotations

import asyncio
import time
from functools import lru_cache
from pathlib import Path

import structlog
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.db import Database
from app.health.schemas import DatabaseCheck, MigrationCheck, ReadinessChecks, ReadinessResponse

logger = structlog.get_logger(__name__)

API_ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_DIR = API_ROOT / "alembic"
DB_CHECK_TIMEOUT_SECONDS = 3.0

_DB_ERRORS = (SQLAlchemyError, OSError, TimeoutError)


@lru_cache
def expected_migration_head() -> str | None:
    """The single Alembic head revision shipped with this build."""
    heads = ScriptDirectory(str(ALEMBIC_DIR)).get_heads()
    if len(heads) > 1:
        raise RuntimeError(f"Multiple Alembic heads found: {heads}; merge them before deploying")
    return heads[0] if heads else None


async def check_database(db: Database) -> DatabaseCheck:
    started = time.perf_counter()
    try:
        async with asyncio.timeout(DB_CHECK_TIMEOUT_SECONDS):
            await db.ping()
    except _DB_ERRORS as exc:
        logger.warning("readiness_database_failed", error_type=type(exc).__name__)
        return DatabaseCheck(status="error", detail="Database is unreachable")
    return DatabaseCheck(status="ok", latency_ms=round((time.perf_counter() - started) * 1000, 1))


async def check_migrations(db: Database) -> MigrationCheck:
    expected = expected_migration_head()
    try:
        async with asyncio.timeout(DB_CHECK_TIMEOUT_SECONDS), db.engine.connect() as conn:
            result = await conn.execute(text("SELECT version_num FROM alembic_version"))
            current = result.scalar_one_or_none()
    except _DB_ERRORS as exc:
        logger.warning("readiness_migrations_failed", error_type=type(exc).__name__)
        return MigrationCheck(
            status="error",
            expected_revision=expected,
            detail="Could not read migration state (has `alembic upgrade head` been run?)",
        )
    if current != expected:
        return MigrationCheck(
            status="error",
            current_revision=current,
            expected_revision=expected,
            detail="Database schema is not at the expected migration revision",
        )
    return MigrationCheck(status="ok", current_revision=current, expected_revision=expected)


async def readiness(db: Database) -> ReadinessResponse:
    database = await check_database(db)
    if database.status == "ok":
        migrations = await check_migrations(db)
    else:
        migrations = MigrationCheck(
            status="error",
            expected_revision=expected_migration_head(),
            detail="Skipped because the database is unreachable",
        )
    ready = database.status == "ok" and migrations.status == "ok"
    return ReadinessResponse(
        status="ready" if ready else "not_ready",
        checks=ReadinessChecks(database=database, migrations=migrations),
    )
