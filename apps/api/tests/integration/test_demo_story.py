"""The demo story end to end: seed, then five months of history through the real API
(leads → recommendations → quotations → orders → payments → installations → tickets), and
the reports reflect it. One test walks the whole system, so a break anywhere shows here."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.timeutil import today_ist
from app.main import create_app
from app.scripts import demo_story
from app.scripts.seed import seed_database
from tests.conftest import make_settings
from tests.fixtures import PASSWORD, _truncate

pytestmark = pytest.mark.db


async def test_the_story_plays_once_and_shows_in_the_reports(migrated_database: str) -> None:
    settings = make_settings(database_url=migrated_database)
    app = create_app(settings)
    try:
        await _truncate(app)
        await seed_database(settings, PASSWORD)
        assert await demo_story.play(app, PASSWORD) is True
        assert await demo_story.play(app, PASSWORD) is False  # runs once

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
            headers={"X-Requested-With": "fetch"},
        ) as admin:
            login = await admin.post(
                "/api/v1/auth/login",
                json={"email": "admin@voltline.test", "password": PASSWORD},
            )
            assert login.status_code == 200, login.text
            today = today_ist()
            period = {
                "from": (today - timedelta(days=170)).isoformat(),
                "to": (today + timedelta(days=7)).isoformat(),
            }
            response = await admin.get("/api/v1/reports/overview", params=period)
            assert response.status_code == 200, response.text
            report: dict[str, Any] = response.json()
            tickets = (await admin.get("/api/v1/tickets")).json()  # open tickets
    finally:
        await app.state.db.dispose()

    sales = report["sales"]
    assert sales["orders"] == 7
    assert sales["cancelled_orders"] == 0
    assert Decimal(sales["collected"]) > 0
    assert Decimal(sales["outstanding"]) > 0  # two orders are part paid
    assert len([m for m in sales["monthly"] if Decimal(m["booked"]) > 0]) >= 4
    assert {c["key"] for c in sales["by_category"]} == {"solar", "cctv", "purifier"}

    leads = report["leads"]
    assert leads["won"] >= 7
    assert leads["lost"] >= 2
    assert "recommendation" in {s["source"] for s in leads["by_source"]}

    service = report["service"]
    assert service["raised"] == 4
    assert (service["sla_met"], service["sla_missed"]) == (2, 1)
    assert service["still_open"] == 1
    assert service["triage"]["hazards_flagged"] == 1
    assert service["triage"]["applied"] == 1

    techs = {t["name"]: t for t in report["technicians"]}
    assert techs["Imran Pasha"]["completed"] == 3
    assert techs["Suresh Kumar"]["completed"] == 3
    assert techs["Suresh Kumar"]["upcoming"] == 1  # tomorrow's installation

    recommendations = report["recommendations"]
    assert recommendations["runs"] >= 7
    assert recommendations["quote_requests"] == 1
    assert recommendations["won_from_recommendations"] == 1
    # every quotation in the story was prepared from a recommendation
    assert recommendations["quotations_from_runs"] == 9
    assert recommendations["orders_from_runs"] == 7
    assert recommendations["quoted_top_three"] + recommendations["quoted_not_recommended"] == 9
    assert report["forecast"]["months_with_orders"] >= 4

    # the hazard ticket raised two hours ago is P1 and waiting for its technician
    urgent = [t for t in tickets["items"] if t["priority"] == "p1"]
    assert len(urgent) == 1
    assert urgent[0]["status"] == "assigned"
