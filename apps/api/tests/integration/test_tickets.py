"""Service (Prompt 5, step 5b): raising tickets with the warranty check and SLA, the
technician's workflow, comments and internal notes, parts from stock, charges, service
visits and maintenance planning."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient, Response

from app.core.timeutil import today_ist
from app.fieldservice.states import MAINTENANCE_CHECKLIST, SERVICE_CHECKLIST, add_months
from tests.fixtures import World
from tests.integration.test_installation import (
    VISITS,
    booked,
    complete,
    started,
    stock_of,
    window,
)
from tests.integration.test_orders import notes_of, outbox

pytestmark = pytest.mark.db

TICKETS = "/api/v1/tickets"
MAINTENANCE = "/api/v1/maintenance"


async def installed(world: World, with_panel: bool = False) -> dict[str, dict[str, Any]]:
    """Install a kit (and optionally a panel without warranty) for Alice; returns her
    products by SKU."""
    items = [{"product_id": str(world.products["kit"]), "quantity": "1"}]
    if with_panel:
        items.append({"product_id": str(world.products["panel"]), "quantity": "1"})
    _, _, visit = await booked(world, items=items, hour=8)
    tech = await started(world, visit)
    assert (await complete(tech, visit["id"])).status_code == 200
    alice = await world.login("cust_a")
    return {a["sku"]: a for a in (await alice.get("/api/v1/assets")).json()["items"]}


async def raise_ticket(client: AsyncClient, **fields: Any) -> Response:
    body = {
        "category": "not_working",
        "subject": "Inverter shows an error",
        "description": "The inverter display shows E02 since this morning.",
        **fields,
    }
    return await client.post(TICKETS, json=body)


async def new_ticket(world: World, **fields: Any) -> tuple[AsyncClient, dict[str, Any]]:
    """Alice raises a ticket about her kit."""
    assets = await installed(world)
    alice = await world.login("cust_a")
    response = await raise_ticket(alice, asset_id=assets["SOL-KIT-3KW"]["id"], **fields)
    assert response.status_code == 201, response.text
    return alice, response.json()


async def assigned(world: World, who: str = "tech") -> tuple[AsyncClient, dict[str, Any]]:
    """A ticket assigned to `who`, plus that technician's client."""
    _, ticket = await new_ticket(world)
    admin = await world.login("admin")
    response = await admin.post(
        f"{TICKETS}/{ticket['id']}/assign", json={"technician_id": str(world.users[who])}
    )
    assert response.status_code == 200, response.text
    return await world.login(who), response.json()


class TestRaising:
    async def test_customer_raises_a_ticket_about_their_product(self, world: World) -> None:
        _, ticket = await new_ticket(world)
        assert ticket["ticket_number"].startswith("TK-")
        assert (ticket["status"], ticket["priority"], ticket["channel"]) == (
            "open",
            "p2",
            "portal",
        )
        assert (ticket["warranty_status"], ticket["is_chargeable"]) == ("in_warranty", False)
        assert ticket["sla_state"] == "on_track"
        deadline = datetime.fromisoformat(ticket["sla_due_at"])
        created = datetime.fromisoformat(ticket["created_at"])
        assert deadline - created == timedelta(hours=24)
        assert ticket["asset"]["product_name"] == "Sol-Kit-3Kw"
        assert [e["event_type"] for e in ticket["events"]] == ["created"]
        assert ticket["actions"] == ["comment"]
        admin = await world.login("admin")
        assert len(await notes_of(admin, "ticket_created")) == 1
        assert len(await outbox(world, "ticket_created")) == 1

    async def test_products_without_warranty_are_chargeable(self, world: World) -> None:
        assets = await installed(world, with_panel=True)
        alice = await world.login("cust_a")
        response = await raise_ticket(
            alice, asset_id=assets["SOL-PNL-540"]["id"], category="performance"
        )
        body = response.json()
        assert (body["warranty_status"], body["is_chargeable"], body["priority"]) == (
            "out_of_warranty",
            True,
            "p3",
        )

    async def test_staff_log_a_phone_call(self, world: World) -> None:
        sales = await world.login("sales")
        response = await raise_ticket(
            sales,
            customer_id=str(world.customers["cust_a"]),
            category="safety",
            subject="Burning smell near the DB",
            priority="p1",
            channel="phone",
        )
        assert response.status_code == 201, response.text
        body = response.json()
        assert (body["warranty_status"], body["channel"], body["priority"]) == (
            "unknown",
            "phone",
            "p1",
        )
        deadline = datetime.fromisoformat(body["sla_due_at"])
        assert deadline - datetime.fromisoformat(body["created_at"]) == timedelta(hours=4)
        alice = await world.login("cust_a")
        assert len(await notes_of(alice, "ticket_created")) == 1
        assert (await raise_ticket(sales)).json()["code"] == "CUSTOMER_REQUIRED"

    async def test_customers_cannot_choose_priority_or_raise_for_others(self, world: World) -> None:
        assets = await installed(world)
        alice = await world.login("cust_a")
        refused = await raise_ticket(alice, priority="p1")
        assert (refused.status_code, refused.json()["code"]) == (422, "FIELD_NOT_ALLOWED")
        other = await raise_ticket(alice, customer_id=str(world.customers["cust_b"]))
        assert other.status_code == 403
        bob = await world.login("cust_b")
        stolen = await raise_ticket(bob, asset_id=assets["SOL-KIT-3KW"]["id"])
        assert (stolen.status_code, stolen.json()["code"]) == (422, "ASSET_NOT_FOUND")
        tech = await world.login("tech")
        assert (await raise_ticket(tech)).status_code == 403

    @pytest.mark.parametrize(
        "fields",
        [
            {"subject": "Hi"},
            {"description": "short"},
            {"category": "angry"},
            {"status": "closed"},
            {"warranty_status": "in_warranty"},
        ],
    )
    async def test_validation(self, world: World, fields: dict[str, Any]) -> None:
        alice = await world.login("cust_a")
        assert (await raise_ticket(alice, **fields)).status_code == 422

    async def test_customers_only_see_their_own_tickets(self, world: World) -> None:
        _, ticket = await new_ticket(world)
        bob = await world.login("cust_b")
        assert (await bob.get(f"{TICKETS}/{ticket['id']}")).status_code == 404
        assert (await bob.get(TICKETS)).json()["total"] == 0
        tech2 = await world.login("tech2")
        assert (await tech2.get(f"{TICKETS}/{ticket['id']}")).status_code == 404
        sales = await world.login("sales2")
        assert (await sales.get(f"{TICKETS}/{ticket['id']}")).status_code == 200


class TestWorkflow:
    async def test_assign_work_resolve_and_confirm(self, world: World) -> None:
        tech, ticket = await assigned(world)
        assert ticket["status"] == "assigned"
        assert ticket["assignee_name"] == "Tara Tech"
        assert ticket["first_response_at"] is not None
        assert len(await notes_of(tech, "ticket_assigned")) == 1
        alice = await world.login("cust_a")
        assert "Tara Tech" in (await notes_of(alice, "ticket_updated"))[0]["title"]

        url = f"{TICKETS}/{ticket['id']}"
        mine = (await tech.get(TICKETS, params={"assigned_to_me": "true"})).json()
        assert [t["id"] for t in mine["items"]] == [ticket["id"]]
        assert (await tech.post(f"{url}/start")).json()["status"] == "in_progress"
        held = await tech.post(f"{url}/hold", json={"reason": "Waiting for a spare fuse"})
        assert held.json()["status"] == "on_hold"
        assert (await tech.post(f"{url}/resume")).json()["status"] == "in_progress"
        resolved = await tech.post(f"{url}/resolve", json={"notes": "Replaced the DC fuse."})
        body = resolved.json()
        assert (body["status"], body["resolution_notes"]) == ("resolved", "Replaced the DC fuse.")
        assert len(await notes_of(alice, "ticket_resolved")) == 1
        assert len(await outbox(world, "ticket_resolved")) == 1

        seen = (await alice.get(url)).json()
        assert seen["actions"] == ["confirm", "reopen", "comment"]
        closed = await alice.post(f"{url}/confirm")
        assert (closed.json()["status"], closed.json()["sla_state"]) == ("closed", "met")
        assert len(await notes_of(tech, "ticket_updated")) == 1
        late = await alice.post(f"{url}/comments", json={"body": "Thanks!"})
        assert (late.status_code, late.json()["code"]) == (409, "TICKET_CLOSED")
        history = [(e["event_type"], e["to_value"]) for e in closed.json()["events"]]
        assert history == [
            ("created", "p2"),
            ("assignment", "Tara Tech"),
            ("status_change", "in_progress"),
            ("status_change", "on_hold"),
            ("status_change", "in_progress"),
            ("status_change", "resolved"),
            ("status_change", "closed"),
        ]

    async def test_only_admins_assign_and_only_the_assignee_works(self, world: World) -> None:
        _, ticket = await new_ticket(world)
        url = f"{TICKETS}/{ticket['id']}"
        sales = await world.login("sales")
        body = {"technician_id": str(world.users["tech"])}
        assert (await sales.post(f"{url}/assign", json=body)).status_code == 403
        admin = await world.login("admin")
        wrong = await admin.post(f"{url}/assign", json={"technician_id": str(world.users["sales"])})
        assert (wrong.status_code, wrong.json()["code"]) == (422, "INVALID_TECHNICIAN")
        tech = await world.login("tech")
        assert (await tech.post(f"{url}/start")).status_code == 404  # not theirs (yet)
        await admin.post(f"{url}/assign", json=body)
        alice = await world.login("cust_a")
        assert (await alice.post(f"{url}/start")).status_code == 403
        assert (await sales.post(f"{url}/start")).status_code == 403
        early = await tech.post(f"{url}/resolve", json={"notes": "Fixed it"})
        assert (early.status_code, early.json()["code"]) == (409, "INVALID_STATE")
        assert (await admin.post(f"{url}/start")).status_code == 200  # admins can cover

    async def test_reopen_returns_the_ticket_to_its_technician(self, world: World) -> None:
        tech, ticket = await assigned(world)
        url = f"{TICKETS}/{ticket['id']}"
        await tech.post(f"{url}/start")
        await tech.post(f"{url}/resolve", json={"notes": "Reset the inverter."})
        alice = await world.login("cust_a")
        reopened = await alice.post(f"{url}/reopen", json={"reason": "Error is back tonight"})
        body = reopened.json()
        assert (body["status"], body["resolved_at"], body["resolution_notes"]) == (
            "assigned",
            None,
            None,
        )
        assert len(await notes_of(tech, "ticket_updated")) == 1
        admin = await world.login("admin")
        assert len(await notes_of(admin, "ticket_updated")) == 1

    async def test_closing_without_a_fix_needs_a_reason(self, world: World) -> None:
        _, ticket = await new_ticket(world)
        admin = await world.login("admin")
        url = f"{TICKETS}/{ticket['id']}/close"
        missing = await admin.post(url, json={})
        assert (missing.status_code, missing.json()["code"]) == (422, "CLOSE_REASON_REQUIRED")
        closed = await admin.post(url, json={"notes": "Duplicate of an earlier call"})
        assert (closed.json()["status"], closed.json()["resolution_notes"]) == (
            "closed",
            "Duplicate of an earlier call",
        )
        sales = await world.login("sales")
        assert (await sales.post(url, json={"notes": "nope"})).status_code == 403

    async def test_list_filters(self, world: World) -> None:
        _, ticket = await new_ticket(world)
        admin = await world.login("admin")
        listed = (await admin.get(TICKETS, params={"q": ticket["ticket_number"]})).json()
        assert [t["id"] for t in listed["items"]] == [ticket["id"]]
        unassigned = (await admin.get(TICKETS, params={"status": "unassigned"})).json()
        assert unassigned["total"] == 1
        assert (await admin.get(TICKETS, params={"breaching": "true"})).json()["total"] == 0
        assert (await admin.get(TICKETS, params={"priority": "p1"})).json()["total"] == 0
        by_asset = await admin.get(TICKETS, params={"asset_id": ticket["asset_id"]})
        assert by_asset.json()["total"] == 1
        assert (await admin.get(TICKETS, params={"status": "bogus"})).status_code == 422


class TestConversation:
    async def test_internal_notes_stay_internal(self, world: World) -> None:
        tech, ticket = await assigned(world)
        url = f"{TICKETS}/{ticket['id']}"
        alice = await world.login("cust_a")
        await alice.post(f"{url}/comments", json={"body": "It beeps every few minutes."})
        assert len(await notes_of(tech, "ticket_comment")) == 1
        await tech.post(f"{url}/comments", json={"body": "Probably the DC fuse.", "internal": True})
        reply = await tech.post(f"{url}/comments", json={"body": "I will visit tomorrow morning."})
        assert reply.status_code == 200
        staff_view = [(e["event_type"], e["body"]) for e in reply.json()["events"]][-3:]
        assert staff_view == [
            ("comment", "It beeps every few minutes."),
            ("internal_note", "Probably the DC fuse."),
            ("comment", "I will visit tomorrow morning."),
        ]
        customer_view = (await alice.get(url)).json()["events"]
        assert "Probably the DC fuse." not in [e["body"] for e in customer_view]
        assert [e["by_customer"] for e in customer_view if e["event_type"] == "comment"] == [
            True,
            False,
        ]
        assert len(await notes_of(alice, "ticket_comment")) == 1
        sneaky = await alice.post(f"{url}/comments", json={"body": "x", "internal": True})
        assert sneaky.status_code == 403
        assert (await alice.post(f"{url}/comments", json={"body": "   "})).status_code == 422


class TestPartsAndCharges:
    async def test_parts_come_out_of_stock(self, world: World) -> None:
        tech, ticket = await assigned(world)
        url = f"{TICKETS}/{ticket['id']}"
        part = {"product_id": str(world.products["panel"]), "quantity": 1}
        early = await tech.post(f"{url}/parts", json=part)
        assert (early.status_code, early.json()["code"]) == (409, "INVALID_STATE")
        await tech.post(f"{url}/start")
        assert await stock_of(world, "panel") == (1, 0)
        used = await tech.post(f"{url}/parts", json=part)
        assert used.status_code == 200, used.text
        [line] = used.json()["parts"]
        assert (line["sku"], line["quantity"], line["unit_price"], line["chargeable"]) == (
            "SOL-PNL-540",
            1,
            None,  # technicians never see prices
            False,  # in warranty
        )
        assert await stock_of(world, "panel") == (0, 0)
        empty = await tech.post(f"{url}/parts", json=part)
        assert (empty.status_code, empty.json()["code"]) == (409, "STOCK_UNAVAILABLE")
        service = await tech.post(
            f"{url}/parts", json={"product_id": str(world.products["service"]), "quantity": 1}
        )
        assert (service.status_code, service.json()["code"]) == (422, "PRODUCT_UNAVAILABLE")
        admin = await world.login("admin")
        assert (await admin.get(url)).json()["parts"][0]["unit_price"] == "14500.00"
        events = (await admin.get(url)).json()["events"]
        assert events[-1]["event_type"] == "part_used"

    async def test_admins_change_priority_and_charges(self, world: World) -> None:
        tech, ticket = await assigned(world)
        admin = await world.login("admin")
        url = f"{TICKETS}/{ticket['id']}"
        current = (await admin.get(url)).json()
        raised = await admin.patch(url, json={"version": current["version"], "priority": "p1"})
        body = raised.json()
        assert body["priority"] == "p1"
        created = datetime.fromisoformat(body["created_at"])
        assert datetime.fromisoformat(body["sla_due_at"]) - created == timedelta(hours=4)
        stale = await admin.patch(url, json={"version": current["version"], "priority": "p3"})
        assert (stale.status_code, stale.json()["code"]) == (409, "VERSION_CONFLICT")
        charged = await admin.patch(
            url,
            json={"version": body["version"], "is_chargeable": True, "charge_amount": "1500.00"},
        )
        assert (charged.json()["is_chargeable"], charged.json()["charge_amount"]) == (
            True,
            "1500.00",
        )
        goodwill = await admin.patch(
            url, json={"version": charged.json()["version"], "is_chargeable": False}
        )
        assert (goodwill.json()["is_chargeable"], goodwill.json()["charge_amount"]) == (
            False,
            None,
        )
        kinds = [e["event_type"] for e in goodwill.json()["events"]]
        assert kinds.count("charge_change") == 2
        assert "priority_change" in kinds
        assert (await tech.get(url)).json()["charge_amount"] is None
        sales = await world.login("sales")
        refused = await sales.patch(url, json={"version": 1, "priority": "p4"})
        assert refused.status_code == 403
        negative = await admin.patch(
            url, json={"version": goodwill.json()["version"], "charge_amount": "-1"}
        )
        assert negative.status_code == 422


class TestServiceVisits:
    async def test_book_and_complete_a_service_visit(self, world: World) -> None:
        _tech, ticket = await assigned(world)
        sales = await world.login("sales")
        url = f"{TICKETS}/{ticket['id']}"
        start, end = window(days=2, hour=10, hours=2)
        body = {
            "scheduled_start": start,
            "scheduled_end": end,
            "technician_ids": [str(world.users["tech2"])],
        }
        booked_visit = await sales.post(f"{url}/visits", json=body)
        assert booked_visit.status_code == 201, booked_visit.text
        detail = booked_visit.json()
        [visit] = detail["visits"]
        assert (visit["type"], visit["ticket_number"]) == ("service", ticket["ticket_number"])
        assert detail["events"][-1]["event_type"] == "visit_booked"
        assert "book_visit" not in detail["actions"]
        again = await sales.post(f"{url}/visits", json=body)
        assert (again.status_code, again.json()["code"]) == (409, "VISIT_ALREADY_BOOKED")
        alice = await world.login("cust_a")
        assert len(await notes_of(alice, "visit_scheduled")) == 2  # installation + service

        # tech2 is on the visit's crew: sees the ticket but cannot work on it
        tech2 = await world.login("tech2")
        assert (await tech2.get(url)).status_code == 200
        not_theirs = await tech2.post(f"{url}/start")
        assert (not_theirs.status_code, not_theirs.json()["code"]) == (409, "NOT_ASSIGNEE")
        job = (await tech2.get(f"{VISITS}/{visit['id']}")).json()
        assert job["about"] == ticket["subject"]
        assert [c["label"] for c in job["checklist"]] == list(SERVICE_CHECKLIST)
        await tech2.post(f"{VISITS}/{visit['id']}/start")
        serials = await tech2.post(
            f"{VISITS}/{visit['id']}/complete",
            json={
                "version": job["version"] + 1,
                "checklist": [{"label": c, "done": True} for c in SERVICE_CHECKLIST],
                "serials": [{"line_no": 1, "serial_numbers": ["X-1"]}],
            },
        )
        assert (serials.status_code, serials.json()["code"]) == (422, "SERIALS_INVALID")
        done = await tech2.post(
            f"{VISITS}/{visit['id']}/complete",
            json={
                "version": job["version"] + 1,
                "checklist": [{"label": c, "done": True} for c in SERVICE_CHECKLIST],
                "notes": "Replaced the fuse.",
            },
        )
        assert done.status_code == 200, done.text
        assert [n["title"] for n in await notes_of(alice, "visit_changed")][-1] == (
            "Your service visit is complete"
        )
        after = (await alice.get(url)).json()
        assert [v["status"] for v in after["visits"]] == ["completed"]
        assert after["status"] == "assigned"  # resolving the ticket is a separate step


class TestMaintenance:
    async def test_plan_book_cancel_and_complete(self, world: World) -> None:
        assets = await installed(world)
        kit = assets["SOL-KIT-3KW"]
        sales = await world.login("sales")
        assert (await sales.get(MAINTENANCE)).json()["total"] == 0  # not due within 30 days
        listed = (await sales.get(MAINTENANCE, params={"within_days": 200})).json()
        [task] = listed["items"]
        today = today_ist()
        assert (task["task"], task["due_on"], task["overdue"]) == (
            "Panel cleaning",
            add_months(today, 6).isoformat(),
            False,
        )
        start, end = window(days=3, hour=9, hours=1)
        body = {
            "scheduled_start": start,
            "scheduled_end": end,
            "technician_ids": [str(world.users["tech"])],
        }
        first = await sales.post(f"{MAINTENANCE}/{task['id']}/visits", json=body)
        assert first.status_code == 201, first.text
        visit = first.json()
        assert (visit["type"], visit["maintenance_task"]) == ("maintenance", "Panel cleaning")
        assert visit["site_address"] == kit["site_address"]
        again = await sales.post(f"{MAINTENANCE}/{task['id']}/visits", json=body)
        assert (again.status_code, again.json()["code"]) == (409, "VISIT_ALREADY_BOOKED")
        skip = await sales.post(f"{MAINTENANCE}/{task['id']}/skip", json={"reason": "Away"})
        assert (skip.status_code, skip.json()["code"]) == (409, "VISIT_ALREADY_BOOKED")
        booked_list = (await sales.get(MAINTENANCE, params={"status": "scheduled"})).json()
        assert booked_list["items"][0]["appointment_number"] == visit["appointment_number"]

        await sales.post(f"{VISITS}/{visit['id']}/cancel", json={"reason": "Customer away"})
        reopened = (await sales.get(MAINTENANCE, params={"within_days": 200})).json()
        assert [t["status"] for t in reopened["items"]] == ["upcoming"]

        second = (await sales.post(f"{MAINTENANCE}/{task['id']}/visits", json=body)).json()
        tech = await started(world, second)
        wrong = await complete(tech, second["id"])  # installation checklist
        assert (wrong.status_code, wrong.json()["code"]) == (422, "CHECKLIST_INCOMPLETE")
        version = (await tech.get(f"{VISITS}/{second['id']}")).json()["version"]
        done = await tech.post(
            f"{VISITS}/{second['id']}/complete",
            json={
                "version": version,
                "checklist": [{"label": c, "done": True} for c in MAINTENANCE_CHECKLIST],
            },
        )
        assert done.status_code == 200, done.text
        alice = await world.login("cust_a")
        detail = (await alice.get(f"/api/v1/assets/{kit['id']}")).json()
        assert [(m["status"], m["due_on"]) for m in detail["maintenance"]] == [
            ("done", add_months(today, 6).isoformat()),
            ("upcoming", add_months(today, 6).isoformat()),
        ]
        assert detail["maintenance"][0]["closed_on"] == today.isoformat()

    async def test_skip_plans_the_next_round(self, world: World) -> None:
        await installed(world)
        sales = await world.login("sales")
        [task] = (await sales.get(MAINTENANCE, params={"within_days": 200})).json()["items"]
        skipped = await sales.post(
            f"{MAINTENANCE}/{task['id']}/skip", json={"reason": "Customer cleans the panels"}
        )
        assert skipped.status_code == 200, skipped.text
        assert (skipped.json()["status"], skipped.json()["skip_reason"]) == (
            "skipped",
            "Customer cleans the panels",
        )
        due = datetime.fromisoformat(task["due_on"]).date()
        [following] = (await sales.get(MAINTENANCE, params={"status": "open"})).json()["items"]
        assert following["due_on"] == add_months(due, 6).isoformat()
        twice = await sales.post(f"{MAINTENANCE}/{task['id']}/skip", json={"reason": "again"})
        assert (twice.status_code, twice.json()["code"]) == (409, "MAINTENANCE_CLOSED")

    async def test_revisit_hands_the_task_back(self, world: World) -> None:
        await installed(world)
        sales = await world.login("sales")
        [task] = (await sales.get(MAINTENANCE, params={"within_days": 200})).json()["items"]
        start, end = window(days=3, hour=9, hours=1)
        visit = (
            await sales.post(
                f"{MAINTENANCE}/{task['id']}/visits",
                json={
                    "scheduled_start": start,
                    "scheduled_end": end,
                    "technician_ids": [str(world.users["tech"])],
                },
            )
        ).json()
        tech = await started(world, visit)
        await tech.post(f"{VISITS}/{visit['id']}/revisit", json={"reason": "No ladder access"})
        [again] = (await sales.get(MAINTENANCE, params={"within_days": 200})).json()["items"]
        assert (again["status"], again["appointment_id"]) == ("upcoming", None)

    async def test_only_planners_see_maintenance(self, world: World) -> None:
        for who in ("tech", "cust_a"):
            client = await world.login(who)
            assert (await client.get(MAINTENANCE)).status_code == 403
