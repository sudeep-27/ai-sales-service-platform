"""Quotations → orders → payments: snapshots, transitions, isolation, idempotency, atomicity."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.audit.models import AuditLog
from app.core.timeutil import today_ist
from app.inventory.models import StockLevel, StockReservation
from app.sales import service as sales_service
from app.sales.models import Order, Quotation
from tests.fixtures import World

pytestmark = pytest.mark.db


async def create_quote(
    client: AsyncClient,
    world: World,
    customer: str = "cust_a",
    items: list[dict[str, Any]] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    payload = {
        "customer_id": str(world.customers[customer]),
        "items": items
        or [{"product_id": str(world.products["kit"]), "quantity": "1", "discount_percent": "5"}],
        **extra,
    }
    response = await client.post("/api/v1/quotations", json=payload)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def sent_quote(world: World, **kwargs: Any) -> tuple[AsyncClient, dict[str, Any]]:
    sales = await world.login("sales")
    quote = await create_quote(sales, world, **kwargs)
    sent = await sales.post(f"/api/v1/quotations/{quote['id']}/send")
    assert sent.status_code == 200, sent.text
    return sales, sent.json()


class TestQuotations:
    async def test_prices_are_snapshotted_and_totals_exact(self, world: World) -> None:
        sales = await world.login("sales")
        quote = await create_quote(sales, world)
        assert quote["status"] == "draft"
        assert quote["quotation_number"].startswith("QT-")
        line = quote["items"][0]
        assert (
            line["unit_price"],
            line["discount_amount"],
            line["tax_amount"],
            line["line_total"],
        ) == (
            "185000.00",
            "9250.00",
            "21090.00",
            "196840.00",
        )
        assert quote["grand_total"] == "196840.00"

        # A later price change must not alter the existing quotation.
        admin = await world.login("admin")
        reprice = await admin.patch(
            f"/api/v1/catalog/products/{world.products['kit']}/price",
            json={"current_price": "199000.00", "tax_rate": "12.00", "version": 1},
        )
        assert reprice.status_code == 200
        again = await sales.get(f"/api/v1/quotations/{quote['id']}")
        assert again.json()["items"][0]["unit_price"] == "185000.00"

    async def test_stale_price_edit_is_rejected(self, world: World) -> None:
        admin = await world.login("admin")
        url = f"/api/v1/catalog/products/{world.products['kit']}/price"
        first = await admin.patch(
            url, json={"current_price": "1.00", "tax_rate": "12", "version": 1}
        )
        assert first.status_code == 200
        stale = await admin.patch(
            url, json={"current_price": "2.00", "tax_rate": "12", "version": 1}
        )
        assert stale.status_code == 409
        assert stale.json()["code"] == "VERSION_CONFLICT"

    async def test_invalid_quotation_payloads(self, world: World) -> None:
        sales = await world.login("sales")
        base = {"customer_id": str(world.customers["cust_a"])}
        cases = [
            {**base, "items": []},
            {**base, "items": [{"product_id": str(world.products["kit"]), "quantity": "0"}]},
            {
                **base,
                "items": [
                    {
                        "product_id": str(world.products["kit"]),
                        "quantity": "1",
                        "discount_percent": "150",
                    }
                ],
            },
            {**base, "items": [{"product_id": "not-a-uuid", "quantity": "1"}]},
            {
                **base,
                "items": [{"product_id": str(world.products["kit"]), "quantity": "1"}],
                "unexpected": True,
            },
        ]
        for payload in cases:
            assert (await sales.post("/api/v1/quotations", json=payload)).status_code == 422, (
                payload
            )
        past = await sales.post(
            "/api/v1/quotations",
            json={
                **base,
                "valid_until": str(today_ist() - timedelta(days=2)),
                "items": [{"product_id": str(world.products["kit"]), "quantity": "1"}],
            },
        )
        assert past.status_code == 422

    async def test_large_discount_requires_admin_approval(self, world: World) -> None:
        sales = await world.login("sales")
        quote = await create_quote(
            sales,
            world,
            items=[
                {
                    "product_id": str(world.products["kit"]),
                    "quantity": "1",
                    "discount_percent": "25",
                }
            ],
        )
        assert quote["discount_requires_approval"] is True
        blocked = await sales.post(f"/api/v1/quotations/{quote['id']}/send")
        assert blocked.status_code == 409
        assert blocked.json()["code"] == "APPROVAL_REQUIRED"
        assert (
            await sales.post(f"/api/v1/quotations/{quote['id']}/submit-approval")
        ).status_code == 200
        assert (await sales.post(f"/api/v1/quotations/{quote['id']}/approve")).status_code == 403

        admin = await world.login("admin")
        assert (await admin.post(f"/api/v1/quotations/{quote['id']}/approve")).status_code == 200
        assert (await sales.post(f"/api/v1/quotations/{quote['id']}/send")).json()[
            "status"
        ] == "sent"

    async def test_invalid_transitions_are_rejected(self, world: World) -> None:
        sales, quote = await sent_quote(world)
        again = await sales.post(f"/api/v1/quotations/{quote['id']}/send")
        assert again.status_code == 409
        assert again.json()["code"] == "INVALID_STATE"
        await sales.post(
            f"/api/v1/quotations/{quote['id']}/reject", json={"reason": "Too expensive"}
        )
        accept_rejected = await sales.post(f"/api/v1/quotations/{quote['id']}/accept")
        assert accept_rejected.status_code == 409

    async def test_salespeople_only_see_their_own_quotations(self, world: World) -> None:
        _, quote = await sent_quote(world)
        other = await world.login("sales2")
        assert (await other.get(f"/api/v1/quotations/{quote['id']}")).status_code == 404
        assert (await other.post(f"/api/v1/quotations/{quote['id']}/accept")).status_code == 404
        listed = (await other.get("/api/v1/quotations")).json()["items"]
        assert quote["id"] not in [q["id"] for q in listed]


class TestCustomerIsolation:
    async def test_customers_never_see_drafts_or_other_customers_records(
        self, world: World
    ) -> None:
        sales = await world.login("sales")
        draft = await create_quote(sales, world)
        alice = await world.login("cust_a")
        bob = await world.login("cust_b")
        assert (
            await alice.get(f"/api/v1/quotations/{draft['id']}")
        ).status_code == 404  # draft is internal

        await sales.post(f"/api/v1/quotations/{draft['id']}/send")
        assert (await alice.get(f"/api/v1/quotations/{draft['id']}")).status_code == 200
        assert (await bob.get(f"/api/v1/quotations/{draft['id']}")).status_code == 404
        assert (await bob.post(f"/api/v1/quotations/{draft['id']}/accept")).status_code == 404
        assert (await bob.get("/api/v1/quotations")).json()["items"] == []

        order = (await alice.post(f"/api/v1/quotations/{draft['id']}/accept")).json()
        assert (await alice.get(f"/api/v1/orders/{order['id']}")).status_code == 200
        assert (await bob.get(f"/api/v1/orders/{order['id']}")).status_code == 404
        assert (await bob.get("/api/v1/orders")).json()["items"] == []

    async def test_customer_cannot_record_payments_or_cancel(self, world: World) -> None:
        _, quote = await sent_quote(world)
        alice = await world.login("cust_a")
        order = (await alice.post(f"/api/v1/quotations/{quote['id']}/accept")).json()
        pay = await alice.post(
            f"/api/v1/orders/{order['id']}/payments", json={"amount": "1.00", "method": "cash"}
        )
        assert pay.status_code == 403
        cancel = await alice.post(
            f"/api/v1/orders/{order['id']}/cancel", json={"reason": "changed mind"}
        )
        assert cancel.status_code == 403


class TestConversion:
    async def test_accept_creates_one_order_and_reserves_stock(self, world: World) -> None:
        _, quote = await sent_quote(
            world,
            items=[
                {"product_id": str(world.products["kit"]), "quantity": "2"},
                {"product_id": str(world.products["service"]), "quantity": "1"},
            ],
        )
        alice = await world.login("cust_a")
        accepted = await alice.post(f"/api/v1/quotations/{quote['id']}/accept")
        assert accepted.status_code == 201, accepted.text
        order = accepted.json()
        assert order["status"] == "confirmed"
        assert order["order_number"].startswith("SO-")
        assert order["grand_total"] == quote["grand_total"]
        assert [i["unit_price"] for i in order["items"]] == [
            i["unit_price"] for i in quote["items"]
        ]

        replay = await alice.post(f"/api/v1/quotations/{quote['id']}/accept")
        assert replay.status_code == 200
        assert replay.json()["id"] == order["id"]

        async with world.app.state.db.session_factory() as s:
            level = (
                await s.execute(
                    select(StockLevel).where(StockLevel.product_id == world.products["kit"])
                )
            ).scalar_one()
            assert (level.on_hand, level.reserved) == (5, 2)
            assert (await s.execute(select(func.count()).select_from(Order))).scalar_one() == 1
            quote_row = (await s.execute(select(Quotation))).scalar_one()
            assert quote_row.status == "converted"
            actions = set((await s.execute(select(AuditLog.action))).scalars())
            assert {"quotation.created", "quotation.sent", "quotation.accepted"} <= actions

    async def test_concurrent_accepts_produce_exactly_one_order(self, world: World) -> None:
        sales, quote = await sent_quote(world)
        alice_1 = await world.login("cust_a")
        alice_2 = await world.login("cust_a")
        responses = await asyncio.gather(
            alice_1.post(f"/api/v1/quotations/{quote['id']}/accept"),
            alice_2.post(f"/api/v1/quotations/{quote['id']}/accept"),
            sales.post(f"/api/v1/quotations/{quote['id']}/accept"),
        )
        assert sorted(r.status_code for r in responses) == [200, 200, 201]
        assert len({r.json()["id"] for r in responses}) == 1
        async with world.app.state.db.session_factory() as s:
            assert (await s.execute(select(func.count()).select_from(Order))).scalar_one() == 1
            level = (
                await s.execute(
                    select(StockLevel).where(StockLevel.product_id == world.products["kit"])
                )
            ).scalar_one()
            assert level.reserved == 1

    async def test_expired_quotation_cannot_be_accepted(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _, quote = await sent_quote(world)
        # The validity date is frozen once sent, so move the clock instead of the quotation.
        later = today_ist() + timedelta(days=60)
        monkeypatch.setattr(sales_service, "today_ist", lambda: later)
        alice = await world.login("cust_a")
        response = await alice.post(f"/api/v1/quotations/{quote['id']}/accept")
        assert response.status_code == 409
        assert response.json()["code"] == "QUOTE_EXPIRED"
        async with world.app.state.db.session_factory() as s:
            assert (await s.execute(select(func.count()).select_from(Order))).scalar_one() == 0

    async def test_insufficient_stock_creates_awaiting_order_without_partial_reservations(
        self, world: World
    ) -> None:
        _, quote = await sent_quote(
            world,
            items=[
                {"product_id": str(world.products["kit"]), "quantity": "1"},
                {"product_id": str(world.products["panel"]), "quantity": "3"},  # only 1 in stock
            ],
        )
        order = (
            await (await world.login("cust_a")).post(f"/api/v1/quotations/{quote['id']}/accept")
        ).json()
        assert order["status"] == "awaiting_stock"
        async with world.app.state.db.session_factory() as s:
            assert (
                await s.execute(select(func.count()).select_from(StockReservation))
            ).scalar_one() == 0
            assert set((await s.execute(select(StockLevel.reserved))).scalars()) == {0}

    async def test_cancel_releases_stock_and_is_final(self, world: World) -> None:
        _, quote = await sent_quote(world)
        order = (
            await (await world.login("cust_a")).post(f"/api/v1/quotations/{quote['id']}/accept")
        ).json()
        admin = await world.login("admin")
        cancelled = await admin.post(
            f"/api/v1/orders/{order['id']}/cancel", json={"reason": "Customer withdrew"}
        )
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"
        again = await admin.post(f"/api/v1/orders/{order['id']}/cancel", json={"reason": "Twice"})
        assert again.status_code == 409
        assert again.json()["code"] == "INVALID_STATE"
        async with world.app.state.db.session_factory() as s:
            level = (
                await s.execute(
                    select(StockLevel).where(StockLevel.product_id == world.products["kit"])
                )
            ).scalar_one()
            assert level.reserved == 0


class TestPayments:
    async def _order(self, world: World) -> tuple[AsyncClient, dict[str, Any]]:
        sales, quote = await sent_quote(world)
        order = (await sales.post(f"/api/v1/quotations/{quote['id']}/accept")).json()
        return sales, order

    async def test_payment_updates_balance(self, world: World) -> None:
        sales, order = await self._order(world)
        response = await sales.post(
            f"/api/v1/orders/{order['id']}/payments", json={"amount": "50000.00", "method": "upi"}
        )
        assert response.status_code == 201
        refreshed = (await sales.get(f"/api/v1/orders/{order['id']}")).json()
        assert refreshed["amount_paid"] == "50000.00"
        assert refreshed["balance_due"] == "146840.00"

    async def test_overpayment_and_float_amounts_rejected(self, world: World) -> None:
        sales, order = await self._order(world)
        over = await sales.post(
            f"/api/v1/orders/{order['id']}/payments", json={"amount": "999999.00", "method": "cash"}
        )
        assert over.status_code == 422
        assert over.json()["code"] == "OVERPAYMENT"
        floaty = await sales.post(
            f"/api/v1/orders/{order['id']}/payments", json={"amount": 10.5, "method": "cash"}
        )
        assert floaty.status_code == 422

    async def test_idempotency_key_prevents_double_recording(self, world: World) -> None:
        sales, order = await self._order(world)
        url = f"/api/v1/orders/{order['id']}/payments"
        headers = {"Idempotency-Key": "pay-0001-abcdef"}
        first = await sales.post(url, json={"amount": "1000.00", "method": "cash"}, headers=headers)
        second = await sales.post(
            url, json={"amount": "1000.00", "method": "cash"}, headers=headers
        )
        assert (first.status_code, second.status_code) == (201, 200)
        assert first.json()["id"] == second.json()["id"]
        reused = await sales.post(
            url, json={"amount": "2000.00", "method": "cash"}, headers=headers
        )
        assert reused.status_code == 409
        assert reused.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
        assert (await sales.get(f"/api/v1/orders/{order['id']}")).json()["amount_paid"] == "1000.00"

    async def test_other_salesperson_cannot_touch_the_order(self, world: World) -> None:
        _, order = await self._order(world)
        other = await world.login("sales2")
        response = await other.post(
            f"/api/v1/orders/{order['id']}/payments", json={"amount": "1.00", "method": "cash"}
        )
        assert response.status_code == 404
