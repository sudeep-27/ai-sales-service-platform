from __future__ import annotations

from typing import Literal

from app.core.schemas import OutputModel

CheckStatus = Literal["ok", "error"]


class LivenessResponse(OutputModel):
    status: Literal["ok"] = "ok"
    service: str
    version: str
    environment: str


class DatabaseCheck(OutputModel):
    status: CheckStatus
    latency_ms: float | None = None
    detail: str | None = None


class MigrationCheck(OutputModel):
    status: CheckStatus
    current_revision: str | None = None
    expected_revision: str | None = None
    detail: str | None = None


class ReadinessChecks(OutputModel):
    database: DatabaseCheck
    migrations: MigrationCheck


class ReadinessResponse(OutputModel):
    status: Literal["ready", "not_ready"]
    checks: ReadinessChecks
