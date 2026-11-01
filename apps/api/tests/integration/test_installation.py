"""Installation (Prompt 5, step 5a): booking technician visits without double booking,
rescheduling and cancelling, the technician's workflow, completion side effects (stock
issued, products registered with serials, warranties and maintenance), installed products
and closing paid orders."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import select

from app.core.timeutil import IST, today_ist
from app.fieldservice.states import INSTALLATION_CHECKLIST, add_months, warranty_end
from app.inventory.models import StockLevel, StockMovement
from tests.fixtures import World
from tests.integration.test_orders import new_order, notes_of, outbox, pay

pytestmark = pytest.mark.db

VISITS = "/api/v1/appointments"
ORDERS = "/api/v1/orders"


def window(days: int = 1, hour: int = 10, hours: float = 3) -> tuple[str, str]:
    """An IST time window `days` from today, starting at `hour`."""
    day = (datetime.now(IST) + timedelta(days=days)).date()
    start = datetime(day.year, day.month, day.day, hour, tzinfo=IST)
    return start.isoformat(), (start + timedelta(hours=hours)).isoformat()


async def book(
    world: World,
    client: AsyncClient,
    order_id: str,
    techs: tuple[str, ...] = ("tech",),
    *,
    days: int = 1,
    hour: int = 10,
    hours: float = 3,
    **extra: Any,
) -> Response:
    start, end = window(days, hour, hours)
    return await client.post(
        VISITS,
        json={
            "order_id": order_id,
            "scheduled_start": start,
            "scheduled_end": end,
            "technician_ids": [str(world.users[t]) for t in techs],
            "site_address": "12 MG Road, Mysuru 570001",
            **extra,
        },
    )


async def booked(
    world: World, techs: tuple[str, ...] = ("tech",), **kwargs: Any
) -> tuple[AsyncClient, dict[str, Any], dict[str, Any]]:
    """An order (one 3 kW kit unless `items` is given) with its installation visit booked."""
    sales, order = await new_order(world, items=kwargs.pop("items", None))
    response = await book(world, sales, order["id"], techs, **kwargs)
    assert response.status_code == 201, response.text
    return sales, order, response.json()


def checklist(done: bool = True) -> list[dict[str, Any]]:
    return [{"label": label, "done": done} for label in INSTALLATION_CHECKLIST]


async def started(world: World, visit: dict[str, Any], who: str = "tech") -> AsyncClient:
    client = await world.login(who)
    response = await client.post(f"{VISITS}/{visit['id']}/start")
    assert response.status_code == 200, response.text
    return client


async def complete(
    client: AsyncClient, visit_id: str, serials: list[dict[str, Any]] | None = None, **extra: Any
) -> Response:
    version = (await client.get(f"{VISITS}/{visit_id}")).json()["version"]
    return await client.post(
        f"{VISITS}/{visit_id}/complete",
        json={
            "version": version,
            "checklist": checklist(),
            "serials": serials or [],
            **extra,
        },
    )


async def stock_of(world: World, key: str) -> tuple[int, int]:
    async with world.app.state.db.session_factory() as session:
        level = (
            await session.execute(
                select(StockLevel).where(StockLevel.product_id == world.products[key])
            )
        ).scalar_one()
        return level.on_hand, level.reserved


class TestBooking:
    async def test_booking_schedules_the_order_and_tells_everyone(self, world: World) -> None:
        sales, order, visit = await booked(world, instructions="Dog in the garden")
        assert visit["appointment_number"].startswith("JB-")
        assert (visit["status"], visit["type"], visit["order_number"]) == (
            "scheduled",
            "installation",
            order["order_number"],
        )
        assert [t["full_name"] for t in visit["technicians"]] == ["Tara Tech"]
        assert visit["actions"] == ["reschedule", "cancel"]  # sales books; does not do the work
        assert [i["sku"] for i in visit["items"]] == ["SOL-KIT-3KW"]
        assert "unit_price" not in visit["items"][0]
        assert (await sales.get(f"{ORDERS}/{order['id']}")).json()["status"] == "scheduled"

        tech = await world.login("tech")
        assert len(await notes_of(tech, "job_assigned")) == 1
        on_crew = (await tech.get(f"{VISITS}/{visit['id']}")).json()
        assert on_crew["actions"] == ["en_route", "start"]
        assert on_crew["instructions"] == "Dog in the garden"
        alice = await world.login("cust_a")
        assert len(await notes_of(alice, "visit_scheduled")) == 1
        seen = (await alice.get(f"{VISITS}/{visit['id']}")).json()
        assert seen["actions"] == []
        assert seen["instructions"] is None  # internal note for the crew
        assert seen["technicians"][0]["phone"] is None
        assert len(await outbox(world, "visit_scheduled")) == 1

        summary = (await sales.get(f"{ORDERS}/{order['id']}/installation")).json()
        assert summary["can_schedule"] is False
        assert summary["schedule_blocked_reason"] == "An installation visit is already booked."
        assert [v["id"] for v in summary["visits"]] == [visit["id"]]

    async def test_a_technician_cannot_be_double_booked(self, world: World) -> None:
        sales, _, _ = await booked(world, hour=10, hours=3)
        _, other = await new_order(world)
        clash = await book(world, sales, other["id"], ("tech",), hour=12, hours=2)
        assert clash.status_code == 409
        assert clash.json()["code"] == "TECHNICIAN_UNAVAILABLE"
        assert "Tara Tech" in clash.json()["detail"]
        start, end = window(hour=12, hours=2)
        options = (
            await sales.get("/api/v1/technicians", params={"start": start, "end": end})
        ).json()
        assert {o["full_name"]: o["busy"] for o in options} == {
            "Tara Tech": True,
            "Tom Tech": False,
        }
        assert (await book(world, sales, other["id"], ("tech2",), hour=12)).status_code == 201

    async def test_back_to_back_visits_are_allowed(self, world: World) -> None:
        sales, _, _ = await booked(world, hour=10, hours=3)
        _, other = await new_order(world)
        assert (await book(world, sales, other["id"], hour=13, hours=2)).status_code == 201

    async def test_simultaneous_bookings_cannot_both_win(self, world: World) -> None:
        """Both requests pass the friendly check; the exclusion constraint decides."""
        sales, first = await new_order(world)
        _, second = await new_order(world)
        other_sales = await world.login("sales")
        results = await asyncio.gather(
            book(world, sales, first["id"], hour=10),
            book(world, other_sales, second["id"], hour=11),
        )
        assert sorted(r.status_code for r in results) == [201, 409]
        loser = next(r for r in results if r.status_code == 409)
        assert loser.json()["code"] == "TECHNICIAN_UNAVAILABLE"

    async def test_order_must_be_ready_and_booked_once(self, world: World) -> None:
        sales, waiting = await new_order(
            world, items=[{"product_id": str(world.products["panel"]), "quantity": "3"}]
        )
        assert waiting["status"] == "awaiting_stock"
        refused = await book(world, sales, waiting["id"])
        assert (refused.status_code, refused.json()["code"]) == (409, "ORDER_NOT_READY")
        summary = (await sales.get(f"{ORDERS}/{waiting['id']}/installation")).json()
        assert summary["can_schedule"] is False
        assert "Reserve stock" in summary["schedule_blocked_reason"]

        _, order, _ = await booked(world)
        again = await book(world, sales, order["id"], ("tech2",))
        assert (again.status_code, again.json()["code"]) == (409, "VISIT_ALREADY_BOOKED")

    @pytest.mark.parametrize(
        ("changes", "status", "code"),
        [
            ({"days": -1}, 422, "VISIT_IN_PAST"),
            ({"hours": 13}, 422, "VISIT_TOO_LONG"),
            ({"hours": 0.25}, 422, "VISIT_TOO_SHORT"),
            ({"days": 200}, 422, "VISIT_TOO_FAR_AHEAD"),
            ({"techs": ("sales",)}, 422, "INVALID_TECHNICIAN"),
            ({"techs": ("tech", "tech")}, 422, "VALIDATION_ERROR"),
            ({"site_address": "x"}, 422, "VALIDATION_ERROR"),
            ({"contact_phone": "12345"}, 422, "VALIDATION_ERROR"),
        ],
    )
    async def test_booking_validation(
        self, world: World, changes: dict[str, Any], status: int, code: str
    ) -> None:
        sales, order = await new_order(world)
        options = dict(changes)
        techs = options.pop("techs", ("tech",))
        response = await book(world, sales, order["id"], techs, **options)
        assert (response.status_code, response.json()["code"]) == (status, code)

    async def test_times_need_a_time_zone(self, world: World) -> None:
        sales, order = await new_order(world)
        day = (datetime.now(IST) + timedelta(days=1)).date().isoformat()
        response = await sales.post(
            VISITS,
            json={
                "order_id": order["id"],
                "scheduled_start": f"{day}T10:00:00",
                "scheduled_end": f"{day}T12:00:00",
                "technician_ids": [str(world.users["tech"])],
                "site_address": "12 MG Road, Mysuru",
            },
        )
        assert response.status_code == 422

    async def test_who_may_book_and_see_visits(self, world: World) -> None:
        sales, order = await new_order(world)
        for who, expected in (("tech", 403), ("cust_a", 403), ("sales2", 404)):
            client = await world.login(who)
            assert (await book(world, client, order["id"])).status_code == expected
        response = await book(world, sales, order["id"])
        visit = response.json()
        for who in ("tech2", "sales2", "cust_b"):
            client = await world.login(who)
            assert (await client.get(f"{VISITS}/{visit['id']}")).status_code == 404
            listed = (await client.get(VISITS, params={"status": "all"})).json()
            assert listed["total"] == 0
        tech = await world.login("tech")
        mine = (await tech.get(VISITS)).json()
        assert [v["id"] for v in mine["items"]] == [visit["id"]]
        assert (await tech.get("/api/v1/technicians")).status_code == 403


class TestRescheduleAndCancel:
    async def test_reschedule_moves_the_visit_and_changes_the_crew(self, world: World) -> None:
        sales, _, visit = await booked(world, hour=10)
        start, end = window(days=2, hour=14, hours=2)
        moved = await sales.post(
            f"{VISITS}/{visit['id']}/reschedule",
            json={
                "version": visit["version"],
                "scheduled_start": start,
                "scheduled_end": end,
                "technician_ids": [str(world.users["tech2"])],
            },
        )
        assert moved.status_code == 200, moved.text
        body = moved.json()
        assert [t["full_name"] for t in body["technicians"]] == ["Tom Tech"]
        assert datetime.fromisoformat(body["scheduled_start"]) == datetime.fromisoformat(start)
        tech = await world.login("tech")
        assert len(await notes_of(tech, "visit_cancelled")) == 1
        assert (await tech.get(f"{VISITS}/{visit['id']}")).status_code == 404
        tech2 = await world.login("tech2")
        assert len(await notes_of(tech2, "job_assigned")) == 1
        alice = await world.login("cust_a")
        assert len(await notes_of(alice, "visit_changed")) == 1

        stale = await sales.post(
            f"{VISITS}/{visit['id']}/reschedule",
            json={
                "version": visit["version"],
                "scheduled_start": start,
                "scheduled_end": end,
                "technician_ids": [str(world.users["tech2"])],
            },
        )
        assert (stale.status_code, stale.json()["code"]) == (409, "VERSION_CONFLICT")

    async def test_rescheduling_into_a_clash_is_refused(self, world: World) -> None:
        sales, _, _ = await booked(world, hour=10)
        _, _, other = await booked(world, techs=("tech2",), hour=10)
        start, end = window(hour=11, hours=1)
        response = await sales.post(
            f"{VISITS}/{other['id']}/reschedule",
            json={
                "version": other["version"],
                "scheduled_start": start,
                "scheduled_end": end,
                "technician_ids": [str(world.users["tech"])],
            },
        )
        assert (response.status_code, response.json()["code"]) == (409, "TECHNICIAN_UNAVAILABLE")

    async def test_cancel_frees_the_crew_and_returns_the_order(self, world: World) -> None:
        sales, order, visit = await booked(world, hour=10)
        blocked = await (await world.login("admin")).post(
            f"{ORDERS}/{order['id']}/cancel", json={"reason": "Customer changed their mind"}
        )
        assert (blocked.status_code, blocked.json()["code"]) == (409, "ORDER_HAS_VISIT")

        cancelled = await sales.post(
            f"{VISITS}/{visit['id']}/cancel", json={"reason": "Customer is travelling"}
        )
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["status"] == "cancelled"
        assert cancelled.json()["cancel_reason"] == "Customer is travelling"
        assert (await sales.get(f"{ORDERS}/{order['id']}")).json()["status"] == "confirmed"
        tech = await world.login("tech")
        assert len(await notes_of(tech, "visit_cancelled")) == 1
        assert (await tech.post(f"{VISITS}/{visit['id']}/start")).json()["code"] == "INVALID_STATE"
        assert (
            await sales.post(f"{VISITS}/{visit['id']}/cancel", json={"reason": "again"})
        ).status_code == 409

        _, other = await new_order(world)
        assert (await book(world, sales, other["id"], hour=10)).status_code == 201
        assert (await book(world, sales, order["id"], ("tech2",), hour=10)).status_code == 201


class TestTechnicianWork:
    async def test_full_installation(self, world: World) -> None:
        sales, order, visit = await booked(world)
        assert await stock_of(world, "kit") == (5, 1)
        tech = await world.login("tech")
        on_way = await tech.post(f"{VISITS}/{visit['id']}/en-route")
        assert on_way.json()["status"] == "en_route"
        alice = await world.login("cust_a")
        assert [n["title"] for n in await notes_of(alice, "visit_changed")] == [
            "Your technician is on the way"
        ]
        begun = await tech.post(f"{VISITS}/{visit['id']}/start")
        assert begun.json()["status"] == "in_progress"
        assert begun.json()["actions"] == ["complete", "revisit"]
        assert (await sales.get(f"{ORDERS}/{order['id']}")).json()["status"] == "installing"

        done = await complete(
            tech,
            visit["id"],
            [{"line_no": 1, "serial_numbers": [" inv 2026 0041 "]}],
            notes="Inverter on the east wall.",
        )
        assert done.status_code == 200, done.text
        body = done.json()
        assert body["status"] == "completed"
        assert body["completion_notes"] == "Inverter on the east wall."
        assert all(item["done"] for item in body["checklist"])
        today = today_ist()
        [asset] = body["assets"]
        assert asset["serial_numbers"] == ["INV20260041"]
        assert asset["warranty_ends_on"] == warranty_end(today, 60).isoformat()

        assert await stock_of(world, "kit") == (4, 0)
        async with world.app.state.db.session_factory() as session:
            issued = (
                await session.execute(
                    select(StockMovement).where(StockMovement.movement_type == "issue")
                )
            ).scalar_one()
        assert issued.quantity == -1

        installed = (await sales.get(f"{ORDERS}/{order['id']}")).json()
        assert installed["status"] == "installed"
        assert "close" not in installed["actions"]  # not paid yet
        early = await sales.post(f"{ORDERS}/{order['id']}/close")
        assert (early.status_code, early.json()["code"]) == (409, "ORDER_NOT_PAID")
        await pay(sales, order["id"], installed["balance_due"])
        assert "close" in (await sales.get(f"{ORDERS}/{order['id']}")).json()["actions"]
        closed = await sales.post(f"{ORDERS}/{order['id']}/close")
        assert closed.json()["status"] == "closed"

        assert len(await notes_of(alice, "installation_completed")) == 1
        admin = await world.login("admin")
        assert len(await notes_of(admin, "installation_completed")) == 1
        assert len(await outbox(world, "installation_completed")) == 1
        assert (
            await sales.post(f"{VISITS}/{visit['id']}/cancel", json={"reason": "too late"})
        ).status_code == 409

    async def test_only_the_crew_or_an_admin_works_on_a_visit(self, world: World) -> None:
        sales, _, visit = await booked(world)
        assert (await sales.post(f"{VISITS}/{visit['id']}/start")).status_code == 403
        tech2 = await world.login("tech2")
        assert (await tech2.post(f"{VISITS}/{visit['id']}/start")).status_code == 404
        alice = await world.login("cust_a")
        assert (await alice.post(f"{VISITS}/{visit['id']}/start")).status_code == 403
        admin = await started(world, visit, who="admin")
        assert (await admin.get(f"{VISITS}/{visit['id']}")).json()["status"] == "in_progress"

    async def test_completion_needs_the_checklist(self, world: World) -> None:
        _, _, visit = await booked(world)
        tech = await started(world, visit)
        version = (await tech.get(f"{VISITS}/{visit['id']}")).json()["version"]
        for steps in (checklist(done=False), checklist()[:-1], []):
            response = await tech.post(
                f"{VISITS}/{visit['id']}/complete",
                json={"version": version, "checklist": steps},
            )
            assert (response.status_code, response.json()["code"]) == (
                422,
                "CHECKLIST_INCOMPLETE",
            )
        assert (await tech.get(f"{VISITS}/{visit['id']}")).json()["status"] == "in_progress"

    @pytest.mark.parametrize(
        "serials",
        [
            [{"line_no": 1, "serial_numbers": ["INV-1", "INV-2"]}],  # one unit only
            [{"line_no": 2, "serial_numbers": ["SVC-1"]}],  # service line: nothing to register
            [{"line_no": 1, "serial_numbers": ["bad serial #1"]}],
            [{"line_no": 9, "serial_numbers": ["INV-1"]}],
        ],
    )
    async def test_serial_numbers_are_checked(
        self, world: World, serials: list[dict[str, Any]]
    ) -> None:
        _, _, visit = await booked(
            world,
            items=[
                {"product_id": str(world.products["kit"]), "quantity": "1"},
                {"product_id": str(world.products["service"]), "quantity": "1"},
            ],
        )
        tech = await started(world, visit)
        response = await complete(tech, visit["id"], serials)
        assert (response.status_code, response.json()["code"]) == (422, "SERIALS_INVALID")
        assert response.json()["errors"]

    async def test_a_serial_number_is_registered_once(self, world: World) -> None:
        _, _, first = await booked(world, hour=8)
        tech = await started(world, first)
        serial = [{"line_no": 1, "serial_numbers": ["INV-777"]}]
        assert (await complete(tech, first["id"], serial)).status_code == 200
        _, _, second = await booked(world, hour=14)
        await tech.post(f"{VISITS}/{second['id']}/start")
        duplicate = await complete(tech, second["id"], serial)
        assert (duplicate.status_code, duplicate.json()["code"]) == (
            409,
            "SERIAL_ALREADY_REGISTERED",
        )
        # nothing from the failed completion was kept
        assert (await tech.get(f"{VISITS}/{second['id']}")).json()["status"] == "in_progress"
        assert await stock_of(world, "kit") == (4, 1)

    async def test_revisit_keeps_the_order_installing(self, world: World) -> None:
        sales, order, visit = await booked(world, hour=9, hours=2)
        tech = await started(world, visit)
        revisit = await tech.post(
            f"{VISITS}/{visit['id']}/revisit", json={"reason": "Roof clamps missing"}
        )
        assert revisit.json()["status"] == "needs_revisit"
        assert (await sales.get(f"{ORDERS}/{order['id']}")).json()["status"] == "installing"
        assert await stock_of(world, "kit") == (5, 1)  # still reserved
        assert len(await notes_of(sales, "installation_revisit")) == 1
        admin = await world.login("admin")
        assert len(await notes_of(admin, "installation_revisit")) == 1

        second = await book(world, sales, order["id"], days=2)
        assert second.status_code == 201, second.text
        assert (await sales.get(f"{ORDERS}/{order['id']}")).json()["status"] == "installing"
        await tech.post(f"{VISITS}/{second.json()['id']}/start")
        assert (await complete(tech, second.json()["id"])).status_code == 200
        assert (await sales.get(f"{ORDERS}/{order['id']}")).json()["status"] == "installed"
        history = (await sales.get(f"{ORDERS}/{order['id']}/installation")).json()
        assert [v["status"] for v in history["visits"]] == ["needs_revisit", "completed"]
        assert history["schedule_blocked_reason"] == "The installation is already done."

    async def test_stale_completion_is_refused(self, world: World) -> None:
        _, _, visit = await booked(world)
        tech = await started(world, visit)
        response = await tech.post(
            f"{VISITS}/{visit['id']}/complete",
            json={"version": visit["version"], "checklist": checklist()},
        )
        assert (response.status_code, response.json()["code"]) == (409, "VERSION_CONFLICT")


class TestInstalledProducts:
    async def test_customers_see_their_products_and_warranties(self, world: World) -> None:
        _, _, visit = await booked(
            world,
            items=[
                {"product_id": str(world.products["kit"]), "quantity": "1"},
                {"product_id": str(world.products["panel"]), "quantity": "1"},
            ],
        )
        tech = await started(world, visit)
        done = await complete(tech, visit["id"], [{"line_no": 1, "serial_numbers": ["INV-9"]}])
        assert done.status_code == 200, done.text
        today = today_ist()

        alice = await world.login("cust_a")
        listed = (await alice.get("/api/v1/assets")).json()
        assert listed["total"] == 2
        by_sku = {a["sku"]: a for a in listed["items"]}
        kit, panel = by_sku["SOL-KIT-3KW"], by_sku["SOL-PNL-540"]
        assert (kit["warranty_state"], kit["warranty_ends_on"]) == (
            "active",
            warranty_end(today, 60).isoformat(),
        )
        assert kit["next_maintenance_on"] == add_months(today, 6).isoformat()
        assert (panel["warranty_state"], panel["next_maintenance_on"]) == ("none", None)
        detail = (await alice.get(f"/api/v1/assets/{kit['id']}")).json()
        assert detail["serial_numbers"] == ["INV-9"]
        assert [w["type"] for w in detail["warranties"]] == ["manufacturer"]
        assert [(m["task"], m["status"]) for m in detail["maintenance"]] == [
            ("Panel cleaning", "upcoming")
        ]
        assert detail["appointment_number"] == visit["appointment_number"]
        assert (await alice.get("/api/v1/assets", params={"warranty": "expired"})).json()[
            "total"
        ] == 0

        bob = await world.login("cust_b")
        assert (await bob.get("/api/v1/assets")).json()["total"] == 0
        assert (await bob.get(f"/api/v1/assets/{kit['id']}")).status_code == 404
        tech_client = await world.login("tech")
        assert (await tech_client.get("/api/v1/assets")).status_code == 403
        admin = await world.login("admin")
        found = (await admin.get("/api/v1/assets", params={"q": "inv-9"})).json()
        assert [a["id"] for a in found["items"]] == [kit["id"]]
