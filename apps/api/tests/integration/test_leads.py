"""CRM leads: creation, visibility, assignment, status rules, history, scoring,
conversion tracking and the dashboard summary."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import update

from app.crm.models import Lead
from tests.fixtures import World
from tests.integration.test_sales import create_quote

pytestmark = pytest.mark.db


def soon(days: int = 2) -> str:
    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


def lead_payload(**overrides: Any) -> dict[str, Any]:
    return {
        "customer_name": "Meera Joshi",
        "phone": "98450 22222",
        "city": "Mysuru",
        "category_slug": "solar",
        "source": "phone",
        "estimated_value": "185000.00",
        "next_follow_up_at": soon(),
        **overrides,
    }


async def new_lead(client: AsyncClient, **overrides: Any) -> dict[str, Any]:
    response = await client.post("/api/v1/leads", json=lead_payload(**overrides))
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def set_status(client: AsyncClient, lead_id: str, status: str, **extra: Any) -> Any:
    body = {"status": status, **extra}
    if status not in ("lost", "won") and "next_follow_up_at" not in extra:
        body["next_follow_up_at"] = soon()
    return await client.post(f"/api/v1/leads/{lead_id}/status", json=body)


class TestCreation:
    async def test_creates_numbered_lead_and_reuses_customers(self, world: World) -> None:
        sales = await world.login("sales")
        first = await new_lead(sales, assigned_to=str(world.users["sales"]))
        assert first["lead_number"].startswith("LD-")
        assert first["status"] == "new"
        assert first["phone"] == "+919845022222"
        assert first["assigned_to_name"] == "Sam Sales"
        assert [a["type"] for a in first["activities"]] == ["created"]
        second = await new_lead(sales, customer_name="Meera J", phone="+91 98450-22222")
        assert second["customer_id"] == first["customer_id"]  # same phone → same customer
        assert second["lead_number"] != first["lead_number"]

    async def test_existing_portal_customer_is_linked(self, world: World) -> None:
        sales = await world.login("sales")
        lead = await new_lead(sales, phone="+919845000001")
        assert lead["customer_id"] == str(world.customers["cust_a"])

    async def test_invalid_payloads(self, world: World) -> None:
        sales = await world.login("sales")
        past = (datetime.now(UTC) - timedelta(days=3)).isoformat()
        cases = [
            lead_payload(phone="12345"),
            lead_payload(email="not-an-email"),
            lead_payload(estimated_value="-1"),
            lead_payload(next_follow_up_at="2026-10-20T10:00:00"),  # no timezone
            lead_payload(source="tv"),
            lead_payload(city="X"),
            {**lead_payload(), "status": "won"},  # unknown field
        ]
        for payload in cases:
            assert (await sales.post("/api/v1/leads", json=payload)).status_code == 422, payload
        past_response = await sales.post("/api/v1/leads", json=lead_payload(next_follow_up_at=past))
        assert past_response.json()["code"] == "FOLLOW_UP_IN_PAST"
        unknown = await sales.post("/api/v1/leads", json=lead_payload(category_slug="rockets"))
        assert unknown.json()["code"] == "CATEGORY_NOT_FOUND"

    async def test_assignment_on_creation(self, world: World) -> None:
        sales = await world.login("sales")
        denied = await sales.post(
            "/api/v1/leads", json=lead_payload(assigned_to=str(world.users["sales2"]))
        )
        assert denied.status_code == 403
        assert denied.json()["code"] == "ASSIGNMENT_NOT_ALLOWED"

        admin = await world.login("admin")
        assigned = await new_lead(admin, assigned_to=str(world.users["sales2"]))
        assert assigned["assigned_to"] == str(world.users["sales2"])
        tech = await admin.post(
            "/api/v1/leads", json=lead_payload(assigned_to=str(world.users["tech"]))
        )
        assert tech.json()["code"] == "INVALID_ASSIGNEE"

        sales2 = await world.login("sales2")
        alerts = (await sales2.get("/api/v1/notifications")).json()["items"]
        assert [n["kind"] for n in alerts] == ["lead_assigned"]
        assert alerts[0]["link"] == f"/app/leads/{assigned['id']}"


class TestVisibilityAndAssignment:
    async def test_salespeople_see_own_and_unassigned_only(self, world: World) -> None:
        admin = await world.login("admin")
        mine = await new_lead(admin, assigned_to=str(world.users["sales"]))
        theirs = await new_lead(admin, assigned_to=str(world.users["sales2"]), phone="9845033333")
        pool = await new_lead(admin, phone="9845044444")
        sales = await world.login("sales")
        listed = {lead["id"] for lead in (await sales.get("/api/v1/leads")).json()["items"]}
        assert listed == {mine["id"], pool["id"]}
        assert (await sales.get(f"/api/v1/leads/{theirs['id']}")).status_code == 404
        everything = (await admin.get("/api/v1/leads")).json()
        assert everything["total"] == 3

    @pytest.mark.parametrize("who", ["tech", "cust_a"])
    async def test_no_lead_access_for_technicians_or_customers(
        self, world: World, who: str
    ) -> None:
        client = await world.login(who)
        assert (await client.get("/api/v1/leads")).status_code == 403
        assert (await client.get("/api/v1/leads/summary")).status_code == 403
        assert (await client.post("/api/v1/leads", json=lead_payload())).status_code == 403

    async def test_claiming_and_reassigning(self, world: World) -> None:
        admin = await world.login("admin")
        lead = await new_lead(admin)
        sales, sales2 = await world.login("sales"), await world.login("sales2")

        unclaimed = await set_status(sales, lead["id"], "contacted")
        assert unclaimed.status_code == 403
        assert unclaimed.json()["code"] == "LEAD_NOT_ASSIGNED_TO_YOU"

        stealing = await sales.post(
            f"/api/v1/leads/{lead['id']}/assign", json={"user_id": str(world.users["sales2"])}
        )
        assert stealing.status_code == 403
        claimed = await sales.post(
            f"/api/v1/leads/{lead['id']}/assign", json={"user_id": str(world.users["sales"])}
        )
        assert claimed.status_code == 200
        assert claimed.json()["assigned_to_name"] == "Sam Sales"
        # now it belongs to sales: invisible to sales2
        assert (
            await sales2.post(
                f"/api/v1/leads/{lead['id']}/assign", json={"user_id": str(world.users["sales2"])}
            )
        ).status_code == 404
        moved = await admin.post(
            f"/api/v1/leads/{lead['id']}/assign", json={"user_id": str(world.users["sales2"])}
        )
        assert moved.status_code == 200
        assert [a["summary"] for a in moved.json()["activities"]][:2] == [
            "Assigned to Sita Sales",
            "Assigned to Sam Sales",
        ]
        same = await admin.post(
            f"/api/v1/leads/{lead['id']}/assign", json={"user_id": str(world.users["sales2"])}
        )
        assert same.json()["code"] == "NO_CHANGE"


class TestStatusAndHistory:
    async def test_status_rules(self, world: World) -> None:
        sales = await world.login("sales")
        lead = await new_lead(sales, assigned_to=str(world.users["sales"]))
        lid = lead["id"]
        jump = await set_status(sales, lid, "quoted")
        assert jump.status_code == 409
        assert jump.json()["code"] == "INVALID_STATE"
        won = await set_status(sales, lid, "won")
        assert won.json()["code"] == "WON_REQUIRES_ORDER"
        no_reason = await set_status(sales, lid, "lost")
        assert no_reason.status_code == 422
        no_follow_up = await sales.post(f"/api/v1/leads/{lid}/status", json={"status": "contacted"})
        assert no_follow_up.status_code == 422

        contacted = await set_status(sales, lid, "contacted", note="Spoke to the owner")
        assert contacted.status_code == 200
        lost = await set_status(sales, lid, "lost", lost_reason="Bought elsewhere")
        body = lost.json()
        assert (body["status"], body["next_follow_up_at"]) == ("lost", None)
        assert body["closed_at"] is not None
        assert body["activities"][0]["summary"] == "Contacted → Lost — Bought elsewhere"

        closed = await sales.post(
            f"/api/v1/leads/{lid}/activities", json={"type": "call", "summary": "Called again"}
        )
        assert closed.json()["code"] == "LEAD_CLOSED"
        reopened = await set_status(sales, lid, "contacted")
        assert reopened.status_code == 200
        assert reopened.json()["closed_at"] is None
        assert reopened.json()["lost_reason"] is None

    async def test_activities_record_contact_and_follow_ups(self, world: World) -> None:
        sales = await world.login("sales")
        lead = await new_lead(sales, assigned_to=str(world.users["sales"]))
        assert lead["last_contact_at"] is None
        next_week = soon(7)
        logged = await sales.post(
            f"/api/v1/leads/{lead['id']}/activities",
            json={
                "type": "visit",
                "summary": "Site visit: roof is south-facing",
                "outcome": "Wants a 5 kW hybrid",
                "next_follow_up_at": next_week,
            },
        )
        assert logged.status_code == 201
        body = logged.json()
        assert body["last_contact_at"] is not None
        assert body["next_follow_up_at"][:10] == next_week[:10]
        newest = body["activities"][0]
        assert (newest["type"], newest["outcome"], newest["actor_name"]) == (
            "visit",
            "Wants a 5 kW hybrid",
            "Sam Sales",
        )
        note = await sales.post(
            f"/api/v1/leads/{lead['id']}/activities",
            json={"type": "note", "summary": "Prefers mornings"},
        )
        assert note.json()["last_contact_at"] == body["last_contact_at"]  # notes are not contact
        bad = await sales.post(
            f"/api/v1/leads/{lead['id']}/activities",
            json={"type": "status_change", "summary": "hack"},
        )
        assert bad.status_code == 422

    async def test_edits_use_optimistic_locking(self, world: World) -> None:
        sales = await world.login("sales")
        lead = await new_lead(sales, assigned_to=str(world.users["sales"]))
        url = f"/api/v1/leads/{lead['id']}"
        ok = await sales.patch(url, json={"version": lead["version"], "notes": "Call after 6 pm"})
        assert ok.status_code == 200
        assert ok.json()["notes"] == "Call after 6 pm"
        stale = await sales.patch(url, json={"version": lead["version"], "city": "Mandya"})
        assert stale.json()["code"] == "VERSION_CONFLICT"
        cleared = await sales.patch(url, json={"version": ok.json()["version"], "city": None})
        assert cleared.json()["code"] == "FIELD_REQUIRED"


class TestListing:
    async def test_filters_search_and_sorting(self, world: World) -> None:
        admin = await world.login("admin")
        a = await new_lead(
            admin,
            customer_name="Aarav Shah",
            phone="9845055555",
            city="Hassan",
            estimated_value="50000.00",
            assigned_to=str(world.users["sales"]),
        )
        b = await new_lead(
            admin,
            customer_name="Bhavana R",
            phone="9845066666",
            category_slug="solar",
            source="referral",
            estimated_value="400000.00",
            requirements_complete=True,
        )
        async with world.app.state.db.session_factory() as s, s.begin():
            await s.execute(
                update(Lead)
                .where(Lead.id == uuid.UUID(a["id"]))
                .values(next_follow_up_at=datetime.now(UTC) - timedelta(days=1))
            )

        def ids(body: dict[str, Any]) -> list[str]:
            return [item["id"] for item in body["items"]]

        assert ids((await admin.get("/api/v1/leads?overdue=true")).json()) == [a["id"]]
        assert ids((await admin.get("/api/v1/leads?owner=unassigned")).json()) == [b["id"]]
        assert ids((await admin.get(f"/api/v1/leads?owner={world.users['sales']}")).json()) == [
            a["id"]
        ]
        assert ids((await admin.get("/api/v1/leads?q=66666")).json()) == [b["id"]]  # phone digits
        assert ids((await admin.get("/api/v1/leads?q=hassan")).json()) == [a["id"]]
        by_score = (await admin.get("/api/v1/leads?sort=score&dir=desc")).json()
        assert ids(by_score) == [b["id"], a["id"]]
        by_value = (await admin.get("/api/v1/leads?sort=estimated_value&dir=asc")).json()
        assert ids(by_value) == [a["id"], b["id"]]
        paged = (await admin.get("/api/v1/leads?page=2&page_size=1&sort=created_at&dir=asc")).json()
        assert (ids(paged), paged["total"]) == ([b["id"]], 2)
        for bad in ("status=done", "sort=price", "owner=nobody", "category=Bad Slug"):
            assert (await admin.get(f"/api/v1/leads?{bad}")).status_code == 422, bad

    async def test_list_score_matches_explained_score(self, world: World) -> None:
        admin = await world.login("admin")
        leads = [
            await new_lead(
                admin,
                phone="9845070001",
                source="recommendation",
                requirements_complete=True,
                estimated_value="250000.00",
            ),
            await new_lead(admin, phone="9845070002", source="referral", estimated_value=None),
            await new_lead(admin, phone="9845070003", source="website"),
        ]
        old = datetime.now(UTC) - timedelta(days=90)
        async with world.app.state.db.session_factory() as s, s.begin():
            await s.execute(  # stale and idle: both penalties apply
                update(Lead)
                .where(Lead.id == uuid.UUID(leads[2]["id"]))
                .values(created_at=old, last_activity_at=old)
            )
        listed = {i["id"]: i["score"] for i in (await admin.get("/api/v1/leads")).json()["items"]}
        for lead in leads:
            detail = (await admin.get(f"/api/v1/leads/{lead['id']}")).json()
            assert detail["score"] == listed[lead["id"]], detail["score_reasons"]
            assert detail["score"] == max(
                0, min(100, sum(r["points"] for r in detail["score_reasons"]))
            )
        assert listed[leads[0]["id"]] == 45  # 20 + 15 + 10
        assert listed[leads[2]["id"]] == 0  # penalties never go below zero


class TestConversion:
    async def test_quotation_and_order_update_the_lead(self, world: World) -> None:
        sales = await world.login("sales")
        lead = await new_lead(sales, phone="+919845000001", assigned_to=str(world.users["sales"]))
        quote = await create_quote(sales, world, lead_id=lead["id"])
        sent = await sales.post(f"/api/v1/quotations/{quote['id']}/send")
        assert sent.status_code == 200
        after_send = (await sales.get(f"/api/v1/leads/{lead['id']}")).json()
        assert after_send["status"] == "quoted"
        assert after_send["activities"][0]["type"] == "quotation"
        assert [q["quotation_number"] for q in after_send["quotations"]] == [
            quote["quotation_number"]
        ]

        order = (
            await (await world.login("cust_a")).post(f"/api/v1/quotations/{quote['id']}/accept")
        ).json()
        won = (await sales.get(f"/api/v1/leads/{lead['id']}")).json()
        assert (won["status"], won["converted_order_id"], won["converted_order_number"]) == (
            "won",
            order["id"],
            order["order_number"],
        )
        assert won["next_follow_up_at"] is None
        assert won["activities"][0]["type"] == "conversion"

        admin = await world.login("admin")
        summary = (await admin.get("/api/v1/leads/summary")).json()
        assert summary["won_90d"] == 1
        row = next(r for r in summary["team"] if r["name"] == "Sam Sales")
        assert row["won_value_90d"] == order["grand_total"]  # real order value, not the estimate

    async def test_quotation_for_another_customers_lead_is_refused(self, world: World) -> None:
        sales = await world.login("sales")
        lead = await new_lead(sales, phone="+919845000002", assigned_to=str(world.users["sales"]))
        response = await sales.post(
            "/api/v1/quotations",
            json={
                "customer_id": str(world.customers["cust_a"]),
                "lead_id": lead["id"],
                "items": [{"product_id": str(world.products["kit"]), "quantity": "1"}],
            },
        )
        assert response.status_code == 404
        assert response.json()["code"] == "LEAD_NOT_FOUND"


class TestSummary:
    async def test_sales_summary_is_scoped_to_their_leads(self, world: World) -> None:
        admin = await world.login("admin")
        await new_lead(admin, assigned_to=str(world.users["sales"]), estimated_value="100000.00")
        await new_lead(
            admin,
            assigned_to=str(world.users["sales2"]),
            phone="9845088888",
            estimated_value="900000.00",
        )
        sales = await world.login("sales")
        mine = (await sales.get("/api/v1/leads/summary")).json()
        assert (mine["scope"], mine["open_count"], mine["open_pipeline"], mine["team"]) == (
            "mine",
            1,
            "100000.00",
            None,
        )
        team = (await admin.get("/api/v1/leads/summary")).json()
        assert (team["scope"], team["open_count"], team["open_pipeline"]) == (
            "team",
            2,
            "1000000.00",
        )
        assert sum(w["count"] for w in team["new_per_week"]) == 2
        assert {s["status"] for s in team["by_status"]} == {
            "new",
            "contacted",
            "qualified",
            "site_survey",
            "quoted",
        }
