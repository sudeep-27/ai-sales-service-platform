"""Stock overview, movement history, low-stock alerts and notifications."""

from __future__ import annotations

from typing import Any

import pytest
from httpx import AsyncClient

from tests.fixtures import World
from tests.integration.test_sales import sent_quote

pytestmark = pytest.mark.db


async def set_threshold(admin: AsyncClient, product_id: object, threshold: int) -> None:
    detail = (await admin.get(f"/api/v1/catalog/products/{product_id}")).json()
    response = await admin.patch(
        f"/api/v1/catalog/products/{product_id}",
        json={"version": detail["version"], "low_stock_threshold": threshold},
    )
    assert response.status_code == 200, response.text


async def adjust(admin: AsyncClient, world: World, product: str, quantity: int) -> None:
    response = await admin.post(
        "/api/v1/inventory/adjustments",
        json={
            "product_id": str(world.products[product]),
            "location_id": str(world.location_id),
            "quantity": quantity,
            "reason": "Cycle count correction",
        },
    )
    assert response.status_code == 201, response.text


async def low_stock_alerts(client: AsyncClient) -> list[dict[str, Any]]:
    body = (await client.get("/api/v1/notifications")).json()
    return [n for n in body["items"] if n["kind"] == "low_stock"]


class TestStockOverview:
    async def test_totals_are_summed_over_locations(self, world: World) -> None:
        admin = await world.login("admin")
        van = await admin.post("/api/v1/inventory/locations", json={"name": "Van 1", "type": "van"})
        assert van.status_code == 201
        received = await admin.post(
            "/api/v1/inventory/receipts",
            json={
                "product_id": str(world.products["kit"]),
                "location_id": van.json()["id"],
                "quantity": 2,
            },
        )
        assert received.status_code == 201
        stock = (await admin.get("/api/v1/inventory/stock")).json()
        kit = next(r for r in stock["items"] if r["sku"] == "SOL-KIT-3KW")
        assert (kit["on_hand"], kit["available"], len(kit["locations"])) == (7, 7, 2)
        assert "SVC-INSTALL" not in [r["sku"] for r in stock["items"]]  # not a stock item

    async def test_filters_sorting_and_paging(self, world: World) -> None:
        admin = await world.login("admin")
        await set_threshold(admin, world.products["kit"], 6)
        low = (await admin.get("/api/v1/inventory/stock?status=low")).json()
        assert [r["sku"] for r in low["items"]] == ["SOL-KIT-3KW"]
        assert low["items"][0]["is_low"] is True
        await adjust(admin, world, "panel", -1)
        out = (await admin.get("/api/v1/inventory/stock?status=out")).json()
        assert [r["sku"] for r in out["items"]] == ["SOL-PNL-540"]
        ordered = (await admin.get("/api/v1/inventory/stock?sort=-available")).json()
        assert [r["sku"] for r in ordered["items"]] == ["SOL-KIT-3KW", "SOL-PNL-540"]
        paged = (await admin.get("/api/v1/inventory/stock?page=2&page_size=1&sort=sku")).json()
        assert [r["sku"] for r in paged["items"]] == ["SOL-PNL-540"]
        assert paged["total"] == 2
        searched = (await admin.get("/api/v1/inventory/stock?q=pnl")).json()
        assert [r["sku"] for r in searched["items"]] == ["SOL-PNL-540"]

    async def test_technician_reads_stock_without_prices(self, world: World) -> None:
        tech = await world.login("tech")
        response = await tech.get("/api/v1/inventory/stock")
        assert response.status_code == 200
        assert all("price" not in key for row in response.json()["items"] for key in row)

    @pytest.mark.parametrize(
        "path",
        ["/api/v1/inventory/stock", "/api/v1/inventory/movements", "/api/v1/inventory/locations"],
    )
    async def test_customers_have_no_inventory_access(self, world: World, path: str) -> None:
        customer = await world.login("cust_a")
        assert (await customer.get(path)).status_code == 403

    async def test_invalid_query_parameters(self, world: World) -> None:
        admin = await world.login("admin")
        for bad in ("status=empty", "sort=price", "page=0", "page_size=500"):
            assert (await admin.get(f"/api/v1/inventory/stock?{bad}")).status_code == 422, bad


class TestMovementHistory:
    async def test_every_change_is_listed_with_its_actor(self, world: World) -> None:
        admin = await world.login("admin")
        await adjust(admin, world, "kit", -2)
        await admin.post(
            "/api/v1/inventory/receipts",
            json={
                "product_id": str(world.products["kit"]),
                "location_id": str(world.location_id),
                "quantity": 4,
                "reason": "Supplier delivery",
            },
        )
        history = (
            await admin.get(f"/api/v1/inventory/movements?product_id={world.products['kit']}")
        ).json()
        rows = [
            (m["movement_type"], m["quantity"], m["on_hand_after"], m["created_by_name"])
            for m in history["items"]
        ]
        assert rows == [("receipt", 4, 7, "Ada Admin"), ("adjustment", -2, 3, "Ada Admin")]
        only_receipts = (
            await admin.get("/api/v1/inventory/movements?movement_type=receipt")
        ).json()
        assert {m["movement_type"] for m in only_receipts["items"]} == {"receipt"}

    async def test_reservations_appear_in_history(self, world: World) -> None:
        sales, quote = await sent_quote(world)
        await sales.post(f"/api/v1/quotations/{quote['id']}/accept")
        admin = await world.login("admin")
        history = (await admin.get("/api/v1/inventory/movements?movement_type=reservation")).json()
        assert history["total"] == 1
        assert history["items"][0]["reference_type"] == "order_item"


class TestLowStockAlerts:
    async def test_admins_are_alerted_once_when_stock_crosses_the_threshold(
        self, world: World
    ) -> None:
        admin = await world.login("admin")
        await set_threshold(admin, world.products["kit"], 3)
        await adjust(admin, world, "kit", -1)  # 5 -> 4: still above the alert level
        assert await low_stock_alerts(admin) == []
        await adjust(admin, world, "kit", -1)  # 4 -> 3: crosses
        alerts = await low_stock_alerts(admin)
        assert len(alerts) == 1
        assert alerts[0]["link"] == f"/app/inventory?product={world.products['kit']}"
        await adjust(admin, world, "kit", -1)  # stays low: no repeat alert
        assert len(await low_stock_alerts(admin)) == 1
        await adjust(admin, world, "kit", 5)  # back above
        await adjust(admin, world, "kit", -5)  # crosses again
        assert len(await low_stock_alerts(admin)) == 2

    async def test_reservation_can_trigger_an_alert(self, world: World) -> None:
        admin = await world.login("admin")
        await set_threshold(admin, world.products["kit"], 4)
        sales, quote = await sent_quote(world)  # 1 kit
        await sales.post(f"/api/v1/quotations/{quote['id']}/accept")  # 5 -> 4 available
        assert len(await low_stock_alerts(admin)) == 1

    async def test_only_admins_receive_alerts(self, world: World) -> None:
        admin = await world.login("admin")
        await set_threshold(admin, world.products["kit"], 4)  # 5 available: not low yet
        await adjust(admin, world, "kit", -1)
        for who in ("sales", "tech", "cust_a"):
            client = await world.login(who)
            assert await low_stock_alerts(client) == [], who


class TestNotifications:
    async def test_users_can_only_read_and_mark_their_own(self, world: World) -> None:
        admin = await world.login("admin")
        await set_threshold(admin, world.products["kit"], 4)  # 5 available: not low yet
        await adjust(admin, world, "kit", -1)
        body = (await admin.get("/api/v1/notifications")).json()
        assert body["unread_count"] == 1
        notification_id = body["items"][0]["id"]

        sales = await world.login("sales")
        stolen = await sales.post(f"/api/v1/notifications/{notification_id}/read")
        assert stolen.status_code == 404

        marked = await admin.post(f"/api/v1/notifications/{notification_id}/read")
        assert marked.status_code == 200
        assert marked.json()["read_at"] is not None
        assert (await admin.get("/api/v1/notifications")).json()["unread_count"] == 0

    async def test_mark_all_read(self, world: World) -> None:
        admin = await world.login("admin")
        await set_threshold(admin, world.products["kit"], 4)  # 5 available: not low yet
        await adjust(admin, world, "kit", -1)
        await set_threshold(admin, world.products["panel"], 1)
        await adjust(admin, world, "panel", 1)
        await adjust(admin, world, "panel", -1)
        assert (await admin.get("/api/v1/notifications")).json()["unread_count"] == 2
        result = await admin.post("/api/v1/notifications/read-all")
        assert result.json()["updated"] == 2
        unread = (await admin.get("/api/v1/notifications?unread_only=true")).json()
        assert unread["items"] == []

    async def test_paging_and_unread_filter(self, world: World) -> None:
        admin = await world.login("admin")
        await set_threshold(admin, world.products["kit"], 4)  # 5 available: not low yet
        await adjust(admin, world, "kit", -1)
        await set_threshold(admin, world.products["panel"], 1)
        await adjust(admin, world, "panel", 1)
        await adjust(admin, world, "panel", -1)
        everything = (await admin.get("/api/v1/notifications")).json()
        assert (everything["total"], everything["unread_count"]) == (2, 2)
        newest, older = everything["items"]
        first = (await admin.get("/api/v1/notifications?limit=1")).json()
        second = (await admin.get("/api/v1/notifications?limit=1&offset=1")).json()
        assert [n["id"] for n in first["items"] + second["items"]] == [newest["id"], older["id"]]
        assert first["total"] == 2
        await admin.post(f"/api/v1/notifications/{newest['id']}/read")
        unread = (await admin.get("/api/v1/notifications?unread_only=true")).json()
        assert ([n["id"] for n in unread["items"]], unread["total"]) == ([older["id"]], 1)
        assert (await admin.get("/api/v1/notifications")).json()["total"] == 2
        assert (await admin.get("/api/v1/notifications?offset=-1")).status_code == 422

    async def test_anonymous_cannot_read_notifications(self, world: World) -> None:
        assert (await world.anonymous().get("/api/v1/notifications")).status_code == 401
