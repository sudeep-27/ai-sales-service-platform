"""Service intelligence over HTTP: priority explanations, approved troubleshooting per
audience (customer-safe vs technician checks, safety first for hazards) and the
technician brief."""

from __future__ import annotations

from typing import Any

import pytest

from tests.fixtures import World
from tests.integration.test_knowledge import ingest
from tests.integration.test_tickets import TICKETS, new_ticket, raise_ticket

pytestmark = pytest.mark.db

HAZARD = {
    "subject": "Inverter sparking",
    "description": "Sparks and a burning smell from the inverter since this morning.",
}


async def assign(world: World, ticket: dict[str, Any], who: str = "tech") -> Any:
    admin = await world.login("admin")
    response = await admin.post(
        f"{TICKETS}/{ticket['id']}/assign", json={"technician_id": str(world.users[who])}
    )
    assert response.status_code == 200, response.text
    return await world.login(who)


async def guidance(client: Any, ticket: dict[str, Any]) -> dict[str, Any]:
    response = await client.get(f"{TICKETS}/{ticket['id']}/guidance")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


class TestPriorityReason:
    async def test_triage_explains_its_priority(self, world: World) -> None:
        _, ticket = await new_ticket(world, **HAZARD)
        admin = await world.login("admin")
        triage = (await admin.get(f"{TICKETS}/{ticket['id']}")).json()["triage"]
        assert triage["priority_reason"].startswith("P1 (urgent) because the complaint mentions")
        assert "“sparks”" in triage["priority_reason"]


class TestGuidance:
    async def test_customers_get_customer_safe_steps(self, world: World) -> None:
        await ingest(world)
        alice, ticket = await new_ticket(world)
        body = await guidance(alice, ticket)
        assert body["safety_first"] is False
        assert body["notice"] is None
        assert body["passages"], body
        assert not any(p["for_technicians"] for p in body["passages"])
        assert body["passages"][0]["heading"].endswith("The inverter shows an error or has stopped")

    async def test_technicians_also_get_the_technical_checks(self, world: World) -> None:
        await ingest(world)
        _, ticket = await new_ticket(world)
        tech = await assign(world, ticket)
        body = await guidance(tech, ticket)
        technical = [p for p in body["passages"] if p["for_technicians"]]
        assert technical
        assert technical[0]["heading"].endswith("Checks for technicians")

    async def test_hazards_give_customers_only_the_safety_notice(self, world: World) -> None:
        await ingest(world)
        alice, ticket = await new_ticket(world, **HAZARD)
        body = await guidance(alice, ticket)
        assert body["safety_first"] is True
        assert "switch off the main supply" in body["notice"]
        assert body["passages"]
        assert {p["title"] for p in body["passages"]} == {"Electrical safety notice"}
        tech = await assign(world, ticket)
        tech_body = await guidance(tech, ticket)
        assert any(p["for_technicians"] for p in tech_body["passages"])

    async def test_other_customers_cannot_read_it(self, world: World) -> None:
        await ingest(world)
        _, ticket = await new_ticket(world)
        bob = await world.login("cust_b")
        assert (await bob.get(f"{TICKETS}/{ticket['id']}/guidance")).status_code == 404

    async def test_without_documents_there_are_no_passages(self, world: World) -> None:
        bob = await world.login("cust_b")
        ticket = (await raise_ticket(bob)).json()
        body = await guidance(bob, ticket)
        assert body["passages"] == []


class TestBrief:
    async def test_technician_brief(self, world: World) -> None:
        await ingest(world)
        _, ticket = await new_ticket(world, **HAZARD)
        tech = await assign(world, ticket)
        response = await tech.get(f"{TICKETS}/{ticket['id']}/brief")
        assert response.status_code == 200, response.text
        brief = response.json()
        assert brief["headline"].startswith(f"{ticket['ticket_number']} · P1 (urgent)")
        assert "SOL-KIT-3KW" in brief["product"]
        assert brief["problem_source"] == "triage"
        assert brief["warranty"].startswith("In warranty")
        assert "sparks" in brief["safety_terms"]
        assert "Isolate the supply" in brief["safety_note"]
        assert any(c["for_technicians"] for c in brief["checks"])
        assert brief["text"].splitlines()[0] == brief["headline"]
        assert "SAFETY:" in brief["text"]
        assert "+919845000001" not in brief["text"]

    async def test_sales_can_read_it_customers_cannot(self, world: World) -> None:
        alice, ticket = await new_ticket(world)
        sales = await world.login("sales")
        brief = (await sales.get(f"{TICKETS}/{ticket['id']}/brief")).json()
        assert brief["problem"]
        assert brief["checks"] == []  # no documents loaded in this test
        response = await alice.get(f"{TICKETS}/{ticket['id']}/brief")
        assert response.status_code == 403
        assert response.json()["code"] == "STAFF_ONLY"

    async def test_earlier_tickets_on_the_same_product(self, world: World) -> None:
        alice, first = await new_ticket(world)
        response = await raise_ticket(
            alice,
            asset_id=first["asset"]["id"],
            subject="Noise again",
            description="The inverter is humming loudly at night.",
        )
        assert response.status_code == 201, response.text
        second = response.json()
        admin = await world.login("admin")
        brief = (await admin.get(f"{TICKETS}/{second['id']}/brief")).json()
        assert [p["ticket_number"] for p in brief["previous_tickets"]] == [first["ticket_number"]]
