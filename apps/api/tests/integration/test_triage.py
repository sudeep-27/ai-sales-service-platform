"""Ticket triage over HTTP: the safety rule at creation, rule-based suggestions, AI
suggestions with a fake provider (redaction, logging, fallbacks, budget), applying and
re-running suggestions, and who may do what."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import select

from app.ai.llm.client import FakeLLM, LLMError
from app.ai.llm.models import AIInteraction
from app.support.triage import Triager
from tests.fixtures import World
from tests.integration.test_tickets import TICKETS, new_ticket, raise_ticket

pytestmark = pytest.mark.db

GOOD_ANSWER: dict[str, Any] = {
    "category": "performance",
    "urgency": "medium",
    "summary": "Solar generation has dropped by half over two weeks; panels look dusty.",
    "confidence": 0.82,
    "key_symptoms": ["low generation", "dusty panels"],
}
LOW_OUTPUT = {
    "category": "other",
    "subject": "Generation dropped",
    "description": (
        "Units generated dropped by half over two weeks. Call Alice Customer on "
        "98450 11111 or alice@test.example."
    ),
}


def use_llm(world: World, *answers: dict[str, Any] | Exception, budget: int = 100_000) -> FakeLLM:
    fake = FakeLLM(answers=list(answers))
    world.app.state.triager = Triager(llm=fake, timeout_seconds=5, monthly_token_budget=budget)
    return fake


async def interactions(world: World) -> list[AIInteraction]:
    async with world.app.state.db.session_factory() as session:
        return list((await session.execute(select(AIInteraction))).scalars())


class TestSafetyRule:
    async def test_hazard_words_raise_the_priority(self, world: World) -> None:
        _, ticket = await new_ticket(
            world,
            subject="Inverter sparking",
            description="Sparks and a burning smell from the inverter since this morning.",
        )
        assert ticket["priority"] == "p1"
        events = [(e["event_type"], e["to_value"], e["actor_name"]) for e in ticket["events"]]
        assert events[:2] == [("created", "p2", "Alice Customer"), ("priority_change", "p1", None)]
        assert "Safety words found" in ticket["events"][1]["body"]
        admin = await world.login("admin")
        seen = (await admin.get(f"{TICKETS}/{ticket['id']}")).json()
        triage = seen["triage"]
        assert (triage["category"], triage["urgency"], triage["suggested_priority"]) == (
            "safety",
            "critical",
            "p1",
        )
        assert set(triage["safety_terms"]) >= {"sparks", "burning smell"}
        assert "apply_triage" in seen["actions"]  # category is still "not working"

    async def test_staff_choice_of_priority_is_kept(self, world: World) -> None:
        sales = await world.login("sales")
        response = await raise_ticket(
            sales,
            customer_id=str(world.customers["cust_a"]),
            subject="Old shock complaint",
            description="Customer mentioned a small shock last year; now only wants a check.",
            priority="p3",
        )
        assert response.json()["priority"] == "p3"


class TestRuleBasedTriage:
    async def test_every_ticket_gets_a_suggestion_staff_can_see(self, world: World) -> None:
        _, ticket = await new_ticket(world)
        assert ticket["triage"] is None  # never shown to customers
        admin = await world.login("admin")
        seen = (await admin.get(f"{TICKETS}/{ticket['id']}")).json()
        triage = seen["triage"]
        assert triage["source"] == "rules"
        assert triage["model"] is None
        assert triage["prompt_version"].startswith("triage-rules")
        assert triage["category"] == "not_working"
        assert triage["summary"].startswith("Inverter shows an error")
        assert triage["matches_ticket"] is True
        assert "rerun_triage" in seen["actions"]
        assert "apply_triage" not in seen["actions"]
        assert await interactions(world) == []  # no AI provider, nothing sent anywhere

    async def test_apply_the_suggestion(self, world: World) -> None:
        _, ticket = await new_ticket(
            world,
            category="other",
            subject="Purifier leaking",
            description="Water is dripping from the purifier onto the floor.",
        )
        admin = await world.login("admin")
        url = f"{TICKETS}/{ticket['id']}"
        seen = (await admin.get(url)).json()
        assert seen["triage"]["category"] == "leak"
        assert seen["triage"]["matches_ticket"] is False
        stale = await admin.post(f"{url}/triage/apply", json={"version": seen["version"] + 5})
        assert (stale.status_code, stale.json()["code"]) == (409, "VERSION_CONFLICT")
        applied = await admin.post(f"{url}/triage/apply", json={"version": seen["version"]})
        assert applied.status_code == 200, applied.text
        body = applied.json()
        assert (body["category"], body["priority"]) == ("leak", "p2")
        kinds = [e["event_type"] for e in body["events"]]
        assert {"category_change", "priority_change", "triage_applied"} <= set(kinds)
        assert body["triage"]["matches_ticket"] is True
        assert "apply_triage" not in body["actions"]
        again = await admin.post(f"{url}/triage/apply", json={"version": body["version"]})
        assert (again.status_code, again.json()["code"]) == (409, "NO_CHANGE")
        # the customer sees the changes, not the internal "suggestion applied" note
        alice = await world.login("cust_a")
        theirs = [e["event_type"] for e in (await alice.get(url)).json()["events"]]
        assert "triage_applied" not in theirs
        assert "category_change" in theirs

    async def test_admins_change_the_category(self, world: World) -> None:
        _, ticket = await new_ticket(world)
        admin = await world.login("admin")
        url = f"{TICKETS}/{ticket['id']}"
        changed = await admin.patch(url, json={"version": ticket["version"], "category": "noise"})
        body = changed.json()
        assert body["category"] == "noise"
        assert body["events"][-1]["event_type"] == "category_change"
        assert "apply_triage" in body["actions"]  # the suggestion now differs


class TestAiTriage:
    async def test_ai_suggestion_with_redacted_prompt(self, world: World) -> None:
        fake = use_llm(world, GOOD_ANSWER)
        _, ticket = await new_ticket(world, **LOW_OUTPUT)
        admin = await world.login("admin")
        triage = (await admin.get(f"{TICKETS}/{ticket['id']}")).json()["triage"]
        assert (triage["source"], triage["model"], triage["prompt_version"]) == (
            "llm",
            "fake-model",
            "triage-v1",
        )
        assert (triage["category"], triage["suggested_priority"]) == ("performance", "p3")
        assert triage["confidence"] == pytest.approx(0.82)
        prompt = fake.prompts[0]
        assert "<complaint>" in prompt
        for secret in ("98450 11111", "alice@test.example", "Alice"):
            assert secret not in prompt
        logged = await interactions(world)
        assert [(i.status, i.feature, i.entity_id) for i in logged] == [
            ("ok", "triage", uuid_of(ticket))
        ]
        assert "alice@test.example" not in str(logged[0].request_redacted)
        assert logged[0].input_tokens > 0

    async def test_safety_rule_beats_the_model(self, world: World) -> None:
        use_llm(world, {**GOOD_ANSWER, "category": "noise", "urgency": "low"})
        _, ticket = await new_ticket(
            world,
            subject="Buzzing and smoke",
            description="The inverter is buzzing and there is smoke.",
        )
        admin = await world.login("admin")
        triage = (await admin.get(f"{TICKETS}/{ticket['id']}")).json()["triage"]
        assert (triage["source"], triage["category"], triage["urgency"]) == (
            "llm",
            "safety",
            "critical",
        )

    @pytest.mark.parametrize(
        ("answer", "status", "reason"),
        [
            (LLMError("The AI provider did not answer (ReadTimeout)."), "error", "did not answer"),
            ({**GOOD_ANSWER, "category": "explosion"}, "invalid", "not usable"),
            ({**GOOD_ANSWER, "confidence": 7}, "invalid", "not usable"),
        ],
    )
    async def test_failures_fall_back_to_the_rules(
        self, world: World, answer: dict[str, Any] | Exception, status: str, reason: str
    ) -> None:
        use_llm(world, answer)
        _, ticket = await new_ticket(world)
        assert ticket["id"]  # the ticket itself is never affected
        admin = await world.login("admin")
        triage = (await admin.get(f"{TICKETS}/{ticket['id']}")).json()["triage"]
        assert triage["source"] == "rules"
        assert reason in triage["fallback_reason"]
        assert [i.status for i in await interactions(world)] == [status]

    async def test_budget_used_up_means_rules_and_no_call(self, world: World) -> None:
        fake = use_llm(world, GOOD_ANSWER, budget=0)
        _, ticket = await new_ticket(world)
        admin = await world.login("admin")
        triage = (await admin.get(f"{TICKETS}/{ticket['id']}")).json()["triage"]
        assert triage["source"] == "rules"
        assert "budget" in triage["fallback_reason"]
        assert fake.prompts == []
        assert await interactions(world) == []


class TestRerun:
    async def test_admins_rerun_and_others_cannot(self, world: World) -> None:
        _, ticket = await new_ticket(world)
        url = f"{TICKETS}/{ticket['id']}/triage/rerun"
        for who in ("tech", "sales", "cust_a"):
            client = await world.login(who)
            assert (await client.post(url)).status_code == 403
        use_llm(world, GOOD_ANSWER)
        admin = await world.login("admin")
        response = await admin.post(url)
        assert response.status_code == 200, response.text
        assert response.json()["triage"]["source"] == "llm"
        apply = await (await world.login("sales")).post(
            f"{TICKETS}/{ticket['id']}/triage/apply", json={"version": 1}
        )
        assert apply.status_code == 403

    async def test_closed_tickets_are_not_triaged_again(self, world: World) -> None:
        _, ticket = await new_ticket(world)
        admin = await world.login("admin")
        url = f"{TICKETS}/{ticket['id']}"
        closed = await admin.post(f"{url}/close", json={"notes": "Duplicate of an earlier call"})
        assert closed.status_code == 200, closed.text
        refused = await admin.post(f"{url}/triage/rerun")
        assert (refused.status_code, refused.json()["code"]) == (409, "TICKET_CLOSED")


def uuid_of(ticket: dict[str, Any]) -> uuid.UUID:
    return uuid.UUID(ticket["id"])
