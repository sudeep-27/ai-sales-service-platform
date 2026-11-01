"""Orders and payments (Prompt 5, step 4): listing, detail, recording and voiding payments,
cancellation, retrying stock reservation, notifications and database guarantees."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.engagement.models import OutboxMessage
from tests.fixtures import World
from tests.integration.test_sales import create_quote, sent_quote

pytestmark = pytest.mark.db

ORDERS = "/api/v1/orders"


async def new_order(
    world: World, customer: str = "cust_a", items: list[dict[str, Any]] | None = None
) -> tuple[AsyncClient, dict[str, Any]]:
    """A sent quotation accepted by the salesperson on the customer's behalf."""
    sales, quote = await sent_quote(world, customer=customer, items=items)
    accepted = await sales.post(f"/api/v1/quotations/{quote['id']}/accept")
    assert accepted.status_code == 201, accepted.text
    return sales, accepted.json()


async def pay(client: AsyncClient, order_id: str, amount: str, **extra: Any) -> Any:
    return await client.post(
        f"{ORDERS}/{order_id}/payments", json={"amount": amount, "method": "upi", **extra}
    )


async def notes_of(client: AsyncClient, kind: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = (await client.get("/api/v1/notifications")).json()["items"]
    return [n for n in items if n["kind"] == kind]


async def outbox(world: World, template: str) -> list[OutboxMessage]:
    async with world.app.state.db.session_factory() as session:
        return list(
            (
                await session.execute(
                    select(OutboxMessage).where(OutboxMessage.template == template)
                )
            ).scalars()
        )


class TestDetail:
    async def test_detail_shows_customer_quotation_stock_and_actions(self, world: World) -> None:
        _, order = await new_order(
            world,
            items=[
                {"product_id": str(world.products["kit"]), "quantity": "1"},
                {"product_id": str(world.products["service"]), "quantity": "1"},
            ],
        )
        assert order["customer"]["full_name"] == "Alice Customer"
        assert order["quotation_number"].startswith("QT-")
        assert order["payment_status"] == "unpaid"
        assert [(i["stocked"], i["reserved_units"]) for i in order["items"]] == [
            (True, 1),
            (False, None),
        ]
        assert order["actions"] == ["record_payment"]  # sales: no cancel, no void
        admin = await world.login("admin")
        assert (await admin.get(f"{ORDERS}/{order['id']}")).json()["actions"] == [
            "record_payment",
            "cancel",
        ]
        alice = await world.login("cust_a")
        seen = (await alice.get(f"{ORDERS}/{order['id']}")).json()
        assert seen["actions"] == []
        assert seen["created_by_name"] == "Sam Sales"

    async def test_other_people_cannot_see_the_order(self, world: World) -> None:
        _, order = await new_order(world)
        for who in ("sales2", "cust_b"):
            client = await world.login(who)
            assert (await client.get(f"{ORDERS}/{order['id']}")).status_code == 404
        tech = await world.login("tech")
        assert (await tech.get(f"{ORDERS}/{order['id']}")).status_code == 403


class TestPayments:
    async def test_partial_then_full_payment(self, world: World) -> None:
        sales, order = await new_order(world)
        first = await pay(sales, order["id"], "50000.00", reference="UPI-123")
        assert first.status_code == 201, first.text
        assert first.json()["reference"] == "UPI-123"
        partial = (await sales.get(f"{ORDERS}/{order['id']}")).json()
        assert (partial["payment_status"], partial["balance_due"]) == (
            "partially_paid",
            "146840.00",
        )
        assert partial["payments"][0]["recorded_by_name"] == "Sam Sales"
        second = await pay(sales, order["id"], partial["balance_due"])
        assert second.status_code == 201
        paid = (await sales.get(f"{ORDERS}/{order['id']}")).json()
        assert (paid["payment_status"], paid["balance_due"]) == ("paid", "0.00")
        assert "record_payment" not in paid["actions"]
        assert (await pay(sales, order["id"], "1.00")).json()["code"] == "OVERPAYMENT"

    async def test_payment_dates_must_not_be_in_the_future(self, world: World) -> None:
        sales, order = await new_order(world)
        future = (datetime.now(UTC) + timedelta(days=1)).isoformat()
        response = await pay(sales, order["id"], "100.00", received_at=future)
        assert response.status_code == 422
        assert response.json()["code"] == "PAYMENT_DATE_IN_FUTURE"
        naive = await pay(sales, order["id"], "100.00", received_at="2026-10-01T10:00:00")
        assert naive.status_code == 422
        yesterday = (datetime.now(UTC) - timedelta(days=1)).isoformat()
        assert (await pay(sales, order["id"], "100.00", received_at=yesterday)).status_code == 201

    async def test_no_card_details_or_unknown_fields_are_accepted(self, world: World) -> None:
        sales, order = await new_order(world)
        for extra in ({"card_number": "4111111111111111"}, {"status": "paid"}):
            assert (await pay(sales, order["id"], "100.00", **extra)).status_code == 422
        bad_method = await sales.post(
            f"{ORDERS}/{order['id']}/payments", json={"amount": "100.00", "method": "crypto"}
        )
        assert bad_method.status_code == 422
        too_long = await pay(sales, order["id"], "100.00", reference="x" * 121)
        assert too_long.status_code == 422

    async def test_customers_cannot_mark_their_own_order_paid(self, world: World) -> None:
        _, order = await new_order(world)
        alice = await world.login("cust_a")
        assert (await pay(alice, order["id"], "100.00")).status_code == 403
        assert (await alice.get(f"{ORDERS}/{order['id']}")).json()["amount_paid"] == "0.00"

    async def test_recording_a_payment_tells_the_customer(self, world: World) -> None:
        sales, order = await new_order(world)
        await pay(sales, order["id"], "1000.00")
        alice = await world.login("cust_a")
        received = await notes_of(alice, "payment_recorded")
        assert len(received) == 1
        assert received[0]["link"] == f"/app/orders/{order['id']}"
        emails = await outbox(world, "payment_receipt")
        assert [(m.recipient, m.payload["amount"]) for m in emails] == [
            ("alice@test.example", "1000.00")
        ]


class TestVoiding:
    async def test_admin_voids_a_payment_and_the_balance_returns(self, world: World) -> None:
        sales, order = await new_order(world)
        payment = (await pay(sales, order["id"], "5000.00")).json()
        url = f"/api/v1/payments/{payment['id']}/void"
        assert (await sales.post(url, json={"reason": "Wrong amount"})).status_code == 403
        admin = await world.login("admin")
        voided = await admin.post(url, json={"reason": "Cheque bounced"})
        assert voided.status_code == 200, voided.text
        body = voided.json()
        assert (body["amount_paid"], body["payment_status"]) == ("0.00", "unpaid")
        assert body["payments"][0]["status"] == "voided"
        assert body["payments"][0]["void_reason"] == "Cheque bounced"
        assert body["payments"][0]["voided_by_name"] == "Ada Admin"
        again = await admin.post(url, json={"reason": "Again"})
        assert again.status_code == 409
        assert again.json()["code"] == "PAYMENT_ALREADY_VOIDED"
        assert (await admin.post(url, json={"reason": ""})).status_code == 422

    async def test_unknown_payment_is_not_found(self, world: World) -> None:
        admin = await world.login("admin")
        missing = await admin.post(
            "/api/v1/payments/0190a3c4-7d1e-7a2b-9c3d-4e5f6a7b8c9d/void", json={"reason": "x y z"}
        )
        assert missing.status_code == 404


class TestCancellation:
    async def test_paid_orders_cannot_be_cancelled_until_payments_are_voided(
        self, world: World
    ) -> None:
        sales, order = await new_order(world)
        payment = (await pay(sales, order["id"], "100.00")).json()
        admin = await world.login("admin")
        assert "cancel" not in (await admin.get(f"{ORDERS}/{order['id']}")).json()["actions"]
        blocked = await admin.post(f"{ORDERS}/{order['id']}/cancel", json={"reason": "Withdrew"})
        assert blocked.status_code == 409
        assert blocked.json()["code"] == "ORDER_HAS_PAYMENTS"
        await admin.post(f"/api/v1/payments/{payment['id']}/void", json={"reason": "Refunded"})
        cancelled = await admin.post(f"{ORDERS}/{order['id']}/cancel", json={"reason": "Withdrew"})
        assert cancelled.status_code == 200, cancelled.text
        body = cancelled.json()
        assert body["status"] == "cancelled"
        assert body["cancelled_by_name"] == "Ada Admin"
        assert body["cancelled_at"] is not None
        assert body["actions"] == []
        assert [i["reserved_units"] for i in body["items"]] == [0]
        assert (await pay(sales, order["id"], "10.00")).json()["code"] == "ORDER_CANCELLED"

    async def test_cancelling_tells_the_customer_and_the_salesperson(self, world: World) -> None:
        sales, order = await new_order(world)
        admin = await world.login("admin")
        await admin.post(f"{ORDERS}/{order['id']}/cancel", json={"reason": "Site not ready"})
        alice = await world.login("cust_a")
        assert [n["body"] for n in await notes_of(alice, "order_cancelled")] == ["Site not ready"]
        assert len(await notes_of(sales, "order_cancelled")) == 1
        assert [m.payload["reason"] for m in await outbox(world, "order_cancelled")] == [
            "Site not ready"
        ]


class TestStockRetry:
    async def test_waiting_order_is_confirmed_once_stock_arrives(self, world: World) -> None:
        sales, order = await new_order(
            world, items=[{"product_id": str(world.products["panel"]), "quantity": "3"}]
        )
        assert order["status"] == "awaiting_stock"
        assert order["actions"] == ["record_payment", "reserve_stock"]
        url = f"{ORDERS}/{order['id']}/reserve-stock"
        still_short = await sales.post(url)
        assert still_short.status_code == 409
        assert still_short.json()["code"] == "STOCK_UNAVAILABLE"

        admin = await world.login("admin")
        received = await admin.post(
            "/api/v1/inventory/receipts",
            json={
                "product_id": str(world.products["panel"]),
                "location_id": str(world.location_id),
                "quantity": 5,
            },
        )
        assert received.status_code == 201, received.text
        confirmed = await admin.post(url)
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["status"] == "confirmed"
        assert confirmed.json()["items"][0]["reserved_units"] == 3
        assert len(await notes_of(sales, "order_stock_reserved")) == 1
        assert (await admin.post(url)).json()["code"] == "INVALID_STATE"

    async def test_customers_cannot_retry_reservations(self, world: World) -> None:
        _, order = await new_order(
            world, items=[{"product_id": str(world.products["panel"]), "quantity": "3"}]
        )
        alice = await world.login("cust_a")
        assert (await alice.post(f"{ORDERS}/{order['id']}/reserve-stock")).status_code == 403


class TestListing:
    async def test_filters_search_and_scope(self, world: World) -> None:
        sales, unpaid = await new_order(world)
        _, partly = await new_order(world)
        await pay(sales, partly["id"], "10.00")
        _, for_bob = await new_order(world, customer="cust_b")
        admin = await world.login("admin")
        await admin.post(f"{ORDERS}/{for_bob['id']}/cancel", json={"reason": "Duplicate order"})

        def ids(response: Any) -> set[str]:
            return {item["id"] for item in response.json()["items"]}

        open_orders = await sales.get(ORDERS)
        assert ids(open_orders) == {unpaid["id"], partly["id"]}  # cancelled is not open
        assert ids(await sales.get(ORDERS, params={"status": "all"})) == {
            unpaid["id"],
            partly["id"],
            for_bob["id"],
        }
        assert ids(await sales.get(ORDERS, params={"status": "cancelled"})) == {for_bob["id"]}
        assert ids(await sales.get(ORDERS, params={"payment": "unpaid"})) == {unpaid["id"]}
        assert ids(await sales.get(ORDERS, params={"payment": "partially_paid"})) == {partly["id"]}
        assert ids(await sales.get(ORDERS, params={"payment": "outstanding"})) == {
            unpaid["id"],
            partly["id"],
        }
        assert ids(await sales.get(ORDERS, params={"q": unpaid["order_number"]})) == {unpaid["id"]}
        assert ids(await sales.get(ORDERS, params={"q": unpaid["quotation_number"]})) == {
            unpaid["id"]
        }
        row = next(i for i in open_orders.json()["items"] if i["id"] == partly["id"])
        assert (row["customer_name"], row["payment_status"], row["amount_paid"]) == (
            "Alice Customer",
            "partially_paid",
            "10.00",
        )
        page = (await sales.get(ORDERS, params={"status": "all", "page_size": 2, "page": 2})).json()
        assert (page["total"], len(page["items"])) == (3, 1)

        assert (await (await world.login("sales2")).get(ORDERS)).json()["total"] == 0
        alice = await world.login("cust_a")
        assert ids(await alice.get(ORDERS)) == {unpaid["id"], partly["id"]}
        assert (await (await world.login("tech")).get(ORDERS)).status_code == 403

    async def test_invalid_list_parameters(self, world: World) -> None:
        sales = await world.login("sales")
        for params in ({"status": "paid"}, {"payment": "free"}, {"sort": "x"}, {"page": 0}):
            assert (await sales.get(ORDERS, params=params)).status_code == 422


class TestDatabaseGuarantees:
    async def _expect(self, world: World, statement: str, fragment: str) -> None:
        async with world.app.state.db.session_factory() as session:
            with pytest.raises(DBAPIError) as caught:
                async with session.begin():
                    await session.execute(text(statement))
        assert fragment in str(caught.value.orig), str(caught.value.orig)

    async def test_payments_are_fixed_and_match_the_order(self, world: World) -> None:
        sales, order = await new_order(world)
        await pay(sales, order["id"], "100.00")
        await self._expect(world, "DELETE FROM payments", "never deleted")
        await self._expect(world, "UPDATE payments SET amount = 1", "fixed once recorded")
        await self._expect(world, "UPDATE orders SET amount_paid = 50", "does not match")
        await self._expect(
            world,
            "INSERT INTO payments (id, organization_id, payment_number, order_id, amount, method,"
            " received_at) SELECT gen_random_uuid(), organization_id, 'PY-SNEAKY', id, 5, 'cash',"
            " now() FROM orders",
            "does not match",
        )


async def test_drafts_never_become_orders(world: World) -> None:
    sales = await world.login("sales")
    draft = await create_quote(sales, world)
    accepted = await sales.post(f"/api/v1/quotations/{draft['id']}/accept")
    assert accepted.status_code == 409
    assert (await sales.get(ORDERS, params={"status": "all"})).json()["total"] == 0
