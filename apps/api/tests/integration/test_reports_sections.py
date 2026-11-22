"""The report sections added in Prompt 8: quotation conversion, product performance,
voided payments, inventory alerts, open and overdue tickets (each metric as defined in
docs/METRICS.md)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import update

from app.catalog.models import Product
from app.core.timeutil import IST, simulated_clock, today_ist, utcnow
from app.inventory.models import StockLevel
from tests.fixtures import World
from tests.integration.test_orders import new_order, pay
from tests.integration.test_sales import create_quote, sent_quote
from tests.integration.test_tickets import new_ticket

pytestmark = pytest.mark.db

REPORTS = "/api/v1/reports/overview"


async def overview(client: AsyncClient) -> dict[str, Any]:
    response = await client.get(REPORTS)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


class TestQuotations:
    async def test_conversion_counts_each_offer_once(self, world: World) -> None:
        await new_order(world)  # sent and accepted → converted
        sales, waiting = await sent_quote(world, customer="cust_b")
        revised = await sales.post(f"/api/v1/quotations/{waiting['id']}/revise")
        assert revised.status_code == 201, revised.text
        assert (
            await sales.post(f"/api/v1/quotations/{revised.json()['id']}/send")
        ).status_code == 200
        await create_quote(sales, world)  # a draft is never counted
        admin = await world.login("admin")
        q = (await overview(admin))["quotations"]
        # the superseded first version of Bob's quotation is left out
        assert (q["sent"], q["accepted"], q["awaiting_decision"], q["rejected"], q["expired"]) == (
            2,
            1,
            1,
            0,
            0,
        )
        assert q["conversion_rate"] == 0.5
        assert q["win_rate_of_decided"] == 1.0
        assert q["average_days_to_decision"] is not None

    async def test_no_quotations_means_no_rate(self, world: World) -> None:
        admin = await world.login("admin")
        q = (await overview(admin))["quotations"]
        assert (q["sent"], q["conversion_rate"], q["win_rate_of_decided"]) == (0, None, None)


class TestProductsAndPayments:
    async def test_product_performance_and_voids(self, world: World) -> None:
        sales, order = await new_order(world)
        payment = (await pay(sales, order["id"], "1000.00")).json()
        admin = await world.login("admin")
        voided = await admin.post(
            f"/api/v1/payments/{payment['id']}/void", json={"reason": "Cheque bounced"}
        )
        assert voided.status_code == 200, voided.text
        body = await overview(admin)
        [kit] = body["products"]
        assert (kit["sku"], kit["quantity"], kit["orders"], kit["quoted"]) == (
            "SOL-KIT-3KW",
            "1",
            1,
            1,
        )
        assert kit["revenue"] == order["grand_total"]
        assert kit["revenue_share"] == 1.0
        sales_report = body["sales"]
        assert (sales_report["voided_payments"], sales_report["voided_value"]) == (1, "1000.00")
        assert sales_report["collected"] == "0.00"  # a voided payment is not money received


class TestSnapshots:
    async def test_inventory_alerts(self, world: World) -> None:
        async with world.app.state.db.session_factory() as session, session.begin():
            await session.execute(
                update(Product)
                .where(Product.id == world.products["kit"])
                .values(low_stock_threshold=5)
            )
            await session.execute(
                update(StockLevel)
                .where(StockLevel.product_id == world.products["panel"])
                .values(on_hand=0)
            )
        admin = await world.login("admin")
        alerts = (await overview(admin))["inventory"]
        assert (alerts["out_of_stock"], alerts["low_stock"]) == (1, 1)
        assert [(i["sku"], i["state"], i["available"]) for i in alerts["items"]] == [
            ("SOL-PNL-540", "out_of_stock", 0),
            ("SOL-KIT-3KW", "low_stock", 5),
        ]

    async def test_open_and_overdue_tickets(self, world: World) -> None:
        _, ticket = await new_ticket(world)
        admin = await world.login("admin")
        tickets = (await overview(admin))["open_tickets"]
        assert (tickets["open"], tickets["overdue"], tickets["unassigned"]) == (1, 0, 1)
        # a month later the ticket is past its deadline (the report's clock moves, not the data)
        with simulated_clock(utcnow() + timedelta(days=30)):
            later = (await overview(admin))["open_tickets"]
        assert later["overdue"] == 1
        tickets = later
        row = next(p for p in tickets["by_priority"] if p["priority"] == ticket["priority"])
        assert (row["open"], row["overdue"]) == (1, 1)
        assert tickets["oldest_open_days"] is not None


class TestDateBoundaries:
    async def test_a_day_ends_at_midnight_india_time(self, world: World) -> None:
        """23:59:30 IST belongs to that day; 00:00 IST is the next day (docs/METRICS.md)."""
        sales, order = await new_order(world)
        today = today_ist()
        yesterday = today - timedelta(days=1)
        late = datetime.combine(yesterday, time(23, 59, 30), tzinfo=IST)
        midnight = datetime.combine(today, time(0, 0), tzinfo=IST)
        for amount, when in (("100.00", late), ("200.00", midnight)):
            response = await pay(sales, order["id"], amount, received_at=when.isoformat())
            assert response.status_code == 201, response.text
        admin = await world.login("admin")

        async def collected(day: date) -> str:
            response = await admin.get(
                REPORTS, params={"from": day.isoformat(), "to": day.isoformat()}
            )
            assert response.status_code == 200, response.text
            value: str = response.json()["sales"]["collected"]
            return value

        assert await collected(yesterday) == "100.00"
        assert await collected(today) == "200.00"
