from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.health.service import expected_migration_head


async def test_liveness_does_not_need_database(offline_client: AsyncClient) -> None:
    response = await offline_client.get("/api/v1/health/live")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["environment"] == "test"


async def test_readiness_reports_unreachable_database(offline_client: AsyncClient) -> None:
    response = await offline_client.get("/api/v1/health/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["database"]["status"] == "error"
    assert body["checks"]["migrations"]["status"] == "error"
    # No connection strings or driver errors leak to the client.
    assert "nowhere" not in response.text


@pytest.mark.db
async def test_readiness_ok_when_migrated(db_client: AsyncClient) -> None:
    response = await db_client.get("/api/v1/health/ready")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ready"
    assert body["checks"]["database"]["status"] == "ok"
    migrations = body["checks"]["migrations"]
    assert migrations["status"] == "ok"
    assert migrations["current_revision"] == expected_migration_head()


def test_single_migration_head() -> None:
    assert expected_migration_head() is not None


async def test_openapi_served_under_versioned_path(client: AsyncClient) -> None:
    response = await client.get("/api/v1/openapi.json")

    assert response.status_code == 200
    assert "/api/v1/health/ready" in response.json()["paths"]
