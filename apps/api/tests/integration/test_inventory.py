"""Stock: ledger, guards and concurrency."""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import func, select

from app.inventory.models import StockLevel, StockMovement
from app.sales.models import Order
from tests.fixtures import World
from tests.integration.test_sales import create_quote

pytestmark = pytest.mark.db


async def test_receipts_and_adjustments_write_the_ledger(world: World) -> None:
    admin = await world.login("admin")
    body = {"product_id": str(world.products["panel"]), "location_id": str(world.location_id)}
    received = await admin.post("/api/v1/inventory/receipts", json={**body, "quantity": 9})
    assert received.status_code == 201
    assert received.json()["on_hand"] == 10
    adjusted = await admin.post(
        "/api/v1/inventory/adjustments",
        json={**body, "quantity": -4, "reason": "Damaged in transit"},
    )
    assert adjusted.json()["on_hand"] == 6
    async with world.app.state.db.session_factory() as s:
        movements = (
            await s.execute(select(StockMovement.movement_type, StockMovement.quantity))
        ).all()
    assert sorted(movements) == [("adjustment", -4), ("receipt", 9)]


async def test_cannot_remove_reserved_stock(world: World) -> None:
    sales = await world.login("sales")
    quote = await create_quote(
        sales, world, items=[{"product_id": str(world.products["panel"]), "quantity": "1"}]
    )
    await sales.post(f"/api/v1/quotations/{quote['id']}/send")
    await sales.post(f"/api/v1/quotations/{quote['id']}/accept")  # reserves the only panel
    admin = await world.login("admin")
    response = await admin.post(
        "/api/v1/inventory/adjustments",
        json={
            "product_id": str(world.products["panel"]),
            "location_id": str(world.location_id),
            "quantity": -1,
            "reason": "Stock count",
        },
    )
    assert response.status_code == 409
    assert response.json()["code"] == "INSUFFICIENT_STOCK"


async def test_adjustment_requires_reason(world: World) -> None:
    admin = await world.login("admin")
    response = await admin.post(
        "/api/v1/inventory/adjustments",
        json={
            "product_id": str(world.products["panel"]),
            "location_id": str(world.location_id),
            "quantity": 1,
        },
    )
    assert response.status_code == 422


async def test_concurrent_orders_cannot_oversell_the_last_unit(world: World) -> None:
    """Two customers accept quotations for the single remaining panel at the same moment."""
    sales = await world.login("sales")
    quotes = []
    for customer in ("cust_a", "cust_b"):
        q = await create_quote(
            sales,
            world,
            customer=customer,
            items=[{"product_id": str(world.products["panel"]), "quantity": "1"}],
        )
        await sales.post(f"/api/v1/quotations/{q['id']}/send")
        quotes.append(q)
    alice, bob = await world.login("cust_a"), await world.login("cust_b")
    results = await asyncio.gather(
        alice.post(f"/api/v1/quotations/{quotes[0]['id']}/accept"),
        bob.post(f"/api/v1/quotations/{quotes[1]['id']}/accept"),
    )
    statuses = sorted(r.json()["status"] for r in results)
    assert statuses == ["awaiting_stock", "confirmed"]
    async with world.app.state.db.session_factory() as s:
        level = (
            await s.execute(
                select(StockLevel).where(StockLevel.product_id == world.products["panel"])
            )
        ).scalar_one()
        assert (level.on_hand, level.reserved) == (1, 1)
        assert (await s.execute(select(func.count()).select_from(Order))).scalar_one() == 2


async def test_concurrent_receipts_are_all_counted(world: World) -> None:
    admin = await world.login("admin")
    body = {
        "product_id": str(world.products["kit"]),
        "location_id": str(world.location_id),
        "quantity": 1,
    }
    results = await asyncio.gather(
        *(admin.post("/api/v1/inventory/receipts", json=body) for _ in range(8))
    )
    assert all(r.status_code == 201 for r in results)
    async with world.app.state.db.session_factory() as s:
        level = (
            await s.execute(
                select(StockLevel).where(StockLevel.product_id == world.products["kit"])
            )
        ).scalar_one()
    assert level.on_hand == 5 + 8
