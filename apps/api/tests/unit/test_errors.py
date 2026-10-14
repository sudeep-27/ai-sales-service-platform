"""The error contract: every failure is RFC 9457 Problem Details with a request id."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from fastapi import APIRouter
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel, Field

from app.core.errors import PROBLEM_JSON, ConflictError, FieldError, NotFoundError
from app.main import create_app
from tests.conftest import UNREACHABLE_DATABASE_URL, make_settings


class Payload(BaseModel):
    name: str = Field(min_length=2)
    quantity: int = Field(gt=0)


class Order(BaseModel):
    items: list[Payload]


router = APIRouter(prefix="/_test")


@router.get("/not-found")
async def raise_not_found() -> None:
    raise NotFoundError("Quotation not found")


@router.get("/conflict")
async def raise_conflict() -> None:
    raise ConflictError(
        "Version mismatch",
        code="VERSION_CONFLICT",
        errors=[FieldError(field="version", message="stale")],
    )


@router.post("/validate")
async def validate(order: Order) -> Order:
    return order


@router.get("/boom")
async def boom() -> None:
    raise RuntimeError("secret internal detail")


@pytest.fixture
async def error_client() -> AsyncIterator[AsyncClient]:
    app = create_app(make_settings(database_url=UNREACHABLE_DATABASE_URL))
    app.include_router(router)
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
    await app.state.db.dispose()


async def test_app_error_becomes_problem_details(error_client: AsyncClient) -> None:
    response = await error_client.get("/_test/not-found")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith(PROBLEM_JSON)
    body = response.json()
    assert body["code"] == "NOT_FOUND"
    assert body["title"] == "Not found"
    assert body["detail"] == "Quotation not found"
    assert body["request_id"] == response.headers["x-request-id"]


async def test_custom_code_and_field_errors(error_client: AsyncClient) -> None:
    body = (await error_client.get("/_test/conflict")).json()

    assert body["status"] == 409
    assert body["code"] == "VERSION_CONFLICT"
    assert body["errors"] == [{"field": "version", "message": "stale", "code": None}]


async def test_validation_errors_map_to_field_paths(error_client: AsyncClient) -> None:
    response = await error_client.post(
        "/_test/validate", json={"items": [{"name": "x", "quantity": 0}]}
    )

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "VALIDATION_ERROR"
    fields = {e["field"] for e in body["errors"]}
    assert fields == {"items[0].name", "items[0].quantity"}


async def test_unknown_route_is_problem_details(error_client: AsyncClient) -> None:
    response = await error_client.get("/does-not-exist")

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"


async def test_unhandled_exception_hides_internals(error_client: AsyncClient) -> None:
    response = await error_client.get("/_test/boom")

    assert response.status_code == 500
    body = response.json()
    assert body["code"] == "INTERNAL_ERROR"
    assert "secret internal detail" not in response.text
    assert body["request_id"] == response.headers["x-request-id"]


async def test_safe_incoming_request_id_is_reused(error_client: AsyncClient) -> None:
    response = await error_client.get("/_test/not-found", headers={"X-Request-ID": "abc-12345678"})

    assert response.headers["x-request-id"] == "abc-12345678"
    assert response.json()["request_id"] == "abc-12345678"


async def test_unsafe_incoming_request_id_is_replaced(error_client: AsyncClient) -> None:
    response = await error_client.get(
        "/_test/not-found", headers={"X-Request-ID": "bad id\nwith injection"}
    )

    assert response.headers["x-request-id"] != "bad id\nwith injection"
    assert len(response.headers["x-request-id"]) == 32
