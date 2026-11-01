"""Business reports over HTTP: the figures follow the records (orders, payments, leads,
tickets, visits), empty periods show zeros and "no data" rates, periods are validated,
and only admins may read them."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient

from app.core.timeutil import today_ist
from tests.fixtures import World
from tests.integration.test_leads import new_lead, set_status
from tests.integration.test_orders import ORDERS, new_order, pay
from tests.integration.test_sales import create_quote
from tests.integration.test_tickets import new_ticket

pytestmark = pytest.mark.db

REPORTS = "/api/v1/reports/overview"


async def overview(client: AsyncClient, **params: str) -> dict[str, Any]:
    response = await client.get(REPORTS, params=params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


class TestEmptyPeriod:
    async def test_zeros_and_no_rates(self, world: World) -> None:
        admin = await world.login("admin")
        body = await overview(admin, **{"from": "2025-01-01", "to": "2025-03-31"})
        assert body["period"] == {"start": "2025-01-01", "end": "2025-03-31", "months": 3}
        sales = body["sales"]
        assert [m["month"] for m in sales["monthly"]] == ["2025-01", "2025-02", "2025-03"]
        assert [m["label"] for m in sales["monthly"]] == ["Jan 2025", "Feb 2025", "Mar 2025"]
        assert (sales["orders"], sales["booked"], sales["collected"]) == (0, "0.00", "0.00")
        assert sales["average_order_value"] is None
        assert sales["by_category"] == sales["by_salesperson"] == sales["top_products"] == []
        assert body["leads"]["conversion_rate"] is None
        assert [p["status"] for p in body["leads"]["pipeline"]] == [
            "new",
            "contacted",
            "qualified",
            "site_survey",
            "quoted",
        ]
        service = body["service"]
        assert (service["raised"], service["sla_met_rate"]) == (0, None)
        assert [p["priority"] for p in service["by_priority"]] == ["p1", "p2", "p3", "p4"]
        assert service["triage"]["agreement_rate"] is None
        # every active technician is listed, even with nothing to show
        assert [(t["name"], t["completed"], t["booked_hours"]) for t in body["technicians"]] == [
            ("Tara Tech", 0, 0.0),
            ("Tom Tech", 0, 0.0),
        ]
        assert body["recommendations"]["quote_request_rate"] is None
        forecast = body["forecast"]
        assert (forecast["available"], forecast["months_with_orders"]) == (False, 0)
        assert "Not enough sales history" in forecast["message"]


class TestFigures:
    async def test_figures_follow_the_records(self, world: World) -> None:
        # 1. an order for Alice, part paid
        sales, first = await new_order(world)
        assert (await pay(sales, first["id"], "1000.00")).status_code == 201
        # 2. an order for Bob, cancelled
        _, second = await new_order(world, customer="cust_b")
        admin = await world.login("admin")
        cancelled = await admin.post(f"{ORDERS}/{second['id']}/cancel", json={"reason": "Withdrew"})
        assert cancelled.status_code == 200, cancelled.text
        # 3. a phone lead won through its quotation; a referral lead lost
        won_lead = await new_lead(
            sales, phone="+919845000001", assigned_to=str(world.users["sales"])
        )
        quote = await create_quote(sales, world, lead_id=won_lead["id"])
        assert (await sales.post(f"/api/v1/quotations/{quote['id']}/send")).status_code == 200
        alice = await world.login("cust_a")
        accepted = await alice.post(f"/api/v1/quotations/{quote['id']}/accept")
        assert accepted.status_code == 201, accepted.text
        lost_lead = await new_lead(
            sales,
            customer_name="Ravi Rao",
            phone="98450 33333",
            source="referral",
            assigned_to=str(world.users["sales"]),
        )
        lost = await set_status(sales, lost_lead["id"], "lost", lost_reason="Bought elsewhere")
        assert lost.status_code == 200, lost.text
        # 4. a kit installed by Tara (a 3-hour visit tomorrow), then a ticket about it
        await new_ticket(world)

        orders = (await admin.get(ORDERS, params={"status": "all", "page_size": "100"})).json()[
            "items"
        ]
        live = [o for o in orders if o["status"] != "cancelled"]
        booked = sum((Decimal(o["grand_total"]) for o in live), Decimal("0"))
        paid = sum((Decimal(o["amount_paid"]) for o in orders), Decimal("0"))
        assert len(live) == 3

        today = today_ist()
        body = await overview(admin, to=(today + timedelta(days=7)).isoformat())
        s = body["sales"]
        assert s["orders"] == 3
        assert Decimal(s["booked"]) == booked
        assert Decimal(s["collected"]) == paid
        assert s["payments"] >= 1
        assert (s["cancelled_orders"], Decimal(s["cancelled_value"])) == (
            1,
            Decimal(second["grand_total"]),
        )
        assert Decimal(s["outstanding"]) == booked - paid
        assert Decimal(s["average_order_value"]) == (booked / 3).quantize(Decimal("0.01"))
        this_month = next(m for m in s["monthly"] if m["month"] == today.strftime("%Y-%m"))
        assert (this_month["orders"], Decimal(this_month["booked"])) == (3, booked)
        assert [(c["label"], c["count"], Decimal(c["amount"])) for c in s["by_category"]] == [
            ("Solar", 3, booked)
        ]
        assert [(p["label"], p["count"]) for p in s["by_salesperson"]] == [("Sam Sales", 3)]
        assert s["top_products"][0]["sku"] == "SOL-KIT-3KW"

        leads = body["leads"]
        assert (leads["created"], leads["quoted"], leads["won"], leads["lost"]) == (2, 1, 1, 1)
        assert (leads["conversion_rate"], leads["win_rate"]) == (0.5, 0.5)
        assert leads["average_days_to_win"] is not None
        assert {(r["source"], r["created"], r["won"]) for r in leads["by_source"]} == {
            ("phone", 1, 1),
            ("referral", 1, 0),
        }

        service = body["service"]
        assert (service["raised"], service["still_open"], service["resolved"]) == (1, 1, 0)
        assert service["sla_met_rate"] is None  # nothing finished yet
        assert service["open_past_due"] == 0
        assert service["by_category"] == [
            {"key": "not_working", "label": "Not working", "count": 1}
        ]
        triage = service["triage"]
        assert (triage["triaged"], triage["by_ai"], triage["agrees_with_final_category"]) == (
            1,
            0,
            1,
        )
        assert triage["agreement_rate"] == 1.0

        technicians = {t["name"]: t for t in body["technicians"]}
        assert (
            technicians["Tara Tech"]["completed"],
            technicians["Tara Tech"]["booked_hours"],
        ) == (
            1,
            3.0,
        )
        assert technicians["Tara Tech"]["revisit_rate"] == 0.0
        assert technicians["Tom Tech"]["completed"] == 0

        assert body["forecast"]["months_with_orders"] == 1
        assert body["forecast"]["available"] is False

    async def test_sla_met_and_missed(self, world: World) -> None:
        _, ticket = await new_ticket(world)
        admin = await world.login("admin")
        closed = await admin.post(
            f"/api/v1/tickets/{ticket['id']}/close", json={"notes": "Fixed on the phone"}
        )
        assert closed.status_code == 200, closed.text
        service = (await overview(admin))["service"]
        assert (service["sla_met"], service["sla_missed"], service["sla_met_rate"]) == (1, 0, 1.0)


class TestValidationAndAccess:
    @pytest.mark.parametrize(
        ("params", "code"),
        [
            ({"from": "2026-10-02", "to": "2026-10-01"}, "INVALID_PERIOD"),
            ({"from": "2023-01-01", "to": "2026-10-01"}, "PERIOD_TOO_LONG"),
        ],
    )
    async def test_bad_periods(self, world: World, params: dict[str, str], code: str) -> None:
        admin = await world.login("admin")
        response = await admin.get(REPORTS, params=params)
        assert (response.status_code, response.json()["code"]) == (422, code)

    async def test_bad_dates_are_validation_errors(self, world: World) -> None:
        admin = await world.login("admin")
        assert (await admin.get(REPORTS, params={"from": "31-10-2026"})).status_code == 422

    @pytest.mark.parametrize("who", ["sales", "tech", "cust_a"])
    async def test_only_admins(self, world: World, who: str) -> None:
        client = await world.login(who)
        assert (await client.get(REPORTS)).status_code == 403
