"""Customer feedback over HTTP: who may rate what and when, one rating per job, low-rating
alerts, reading a rating back, and the feedback figures in the reports."""

from __future__ import annotations

from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.engagement.models import Notification
from tests.fixtures import World
from tests.integration.test_tickets import TICKETS, assigned, installed, raise_ticket

pytestmark = pytest.mark.db

FEEDBACK = "/api/v1/feedback"


async def resolved_ticket(world: World) -> tuple[AsyncClient, dict[str, Any]]:
    """Alice's ticket, worked and resolved by Tara; returns Alice's client and the ticket."""
    tech, ticket = await assigned(world)
    url = f"{TICKETS}/{ticket['id']}"
    assert (await tech.post(f"{url}/start")).status_code == 200
    resolved = await tech.post(f"{url}/resolve", json={"notes": "Replaced the DC fuse."})
    assert resolved.status_code == 200, resolved.text
    return await world.login("cust_a"), resolved.json()


def rating(ticket: dict[str, Any], stars: int, comment: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"subject_type": "ticket", "subject_id": ticket["id"], "rating": stars}
    if comment is not None:
        body["comment"] = comment
    return body


class TestSubmitting:
    async def test_customer_rates_a_resolved_ticket_once(self, world: World) -> None:
        alice, ticket = await resolved_ticket(world)
        response = await alice.post(FEEDBACK, json=rating(ticket, 5, "Quick and polite."))
        assert response.status_code == 201, response.text
        body = response.json()
        assert (body["rating"], body["reference"], body["follow_up_required"]) == (
            5,
            ticket["ticket_number"],
            False,
        )
        again = await alice.post(FEEDBACK, json=rating(ticket, 1))
        assert again.status_code == 409
        assert again.json()["code"] == "FEEDBACK_EXISTS"
        mine = await alice.get(f"{FEEDBACK}/ticket/{ticket['id']}")
        assert mine.json()["comment"] == "Quick and polite."

    async def test_open_tickets_and_other_customers_jobs_cannot_be_rated(
        self, world: World
    ) -> None:
        bob = await world.login("cust_b")
        open_ticket = (await raise_ticket(bob)).json()
        response = await bob.post(FEEDBACK, json=rating(open_ticket, 4))
        assert response.status_code == 422
        assert response.json()["code"] == "FEEDBACK_NOT_AVAILABLE"
        _, alices = await resolved_ticket(world)
        response = await bob.post(FEEDBACK, json=rating(alices, 1))
        assert response.status_code == 422  # not revealed as someone else's

    async def test_staff_do_not_submit_feedback(self, world: World) -> None:
        _, ticket = await resolved_ticket(world)
        sales = await world.login("sales")
        assert (await sales.post(FEEDBACK, json=rating(ticket, 5))).status_code == 403
        admin = await world.login("admin")
        response = await admin.post(FEEDBACK, json=rating(ticket, 5))
        assert response.status_code == 403
        assert response.json()["code"] == "CUSTOMERS_ONLY"

    @pytest.mark.parametrize(
        "body",
        [
            {"rating": 0},
            {"rating": 6},
            {"rating": 3, "comment": ""},
            {"rating": 3, "comment": "x" * 1001},
        ],
    )
    async def test_invalid_input(self, world: World, body: dict[str, Any]) -> None:
        alice, ticket = await resolved_ticket(world)
        response = await alice.post(
            FEEDBACK, json={"subject_type": "ticket", "subject_id": ticket["id"], **body}
        )
        assert response.status_code == 422

    async def test_low_ratings_alert_the_admins(self, world: World) -> None:
        alice, ticket = await resolved_ticket(world)
        response = await alice.post(FEEDBACK, json=rating(ticket, 2, "Came late, problem is back."))
        assert response.json()["follow_up_required"] is True
        async with world.app.state.db.session_factory() as session:
            alerts = list(
                (
                    await session.execute(
                        select(Notification).where(Notification.kind == "feedback_low")
                    )
                ).scalars()
            )
        assert [a.user_id for a in alerts] == [world.users["admin"]]
        assert alerts[0].title == f"Low rating (2/5) for {ticket['ticket_number']}"


class TestPendingAndReading:
    async def test_pending_lists_finished_unrated_jobs(self, world: World) -> None:
        await installed(world)  # Alice's completed installation
        alice = await world.login("cust_a")
        pending = (await alice.get(f"{FEEDBACK}/pending")).json()
        assert [p["subject_type"] for p in pending] == ["installation"]
        installation = pending[0]
        assert installation["reference"].startswith("JB-")
        assert installation["link"].startswith("/app/orders/")
        response = await alice.post(
            FEEDBACK,
            json={
                "subject_type": "installation",
                "subject_id": installation["subject_id"],
                "rating": 4,
            },
        )
        assert response.status_code == 201, response.text
        assert (await alice.get(f"{FEEDBACK}/pending")).json() == []

    async def test_who_can_read_a_rating(self, world: World) -> None:
        alice, ticket = await resolved_ticket(world)
        await alice.post(FEEDBACK, json=rating(ticket, 4))
        url = f"{FEEDBACK}/ticket/{ticket['id']}"
        assert (await (await world.login("sales")).get(url)).status_code == 200
        assert (await (await world.login("cust_b")).get(url)).status_code == 404
        assert (await (await world.login("tech")).get(url)).status_code == 404


class TestReport:
    async def test_feedback_figures(self, world: World) -> None:
        alice, ticket = await resolved_ticket(world)
        await alice.post(FEEDBACK, json=rating(ticket, 2, "Problem came back."))
        admin = await world.login("admin")
        report = (await admin.get("/api/v1/reports/overview")).json()["feedback"]
        assert report["responses"] == 1
        assert report["average_rating"] == 2.0
        assert report["distribution"] == [0, 1, 0, 0, 0]
        assert report["low_ratings"] == 1
        # the resolved ticket and the installation behind it finished in the period
        assert report["finished_jobs"] == 2
        assert report["rated_jobs"] == 1
        assert report["response_rate"] == 0.5
        assert [(t["name"], t["responses"]) for t in report["by_technician"]] == [("Tara Tech", 1)]
        assert report["recent_comments"][0]["comment"] == "Problem came back."
