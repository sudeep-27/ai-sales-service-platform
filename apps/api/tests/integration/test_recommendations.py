"""Recommendations over HTTP: questionnaires, runs with explanations, who sees which run,
and turning a run into a quote request (a lead for the sales team)."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update

from app.ai.recommender import rules
from app.catalog.models import Category, Product
from app.inventory.models import StockLevel
from app.tenancy.models import Organization
from tests.fixtures import World
from tests.integration.test_leads import new_lead

pytestmark = pytest.mark.db

BASE = "/api/v1/recommendations"
SOLAR_300 = {"monthly_units_kwh": 300, "supply_phase": "single"}


async def stock_catalogue(world: World) -> dict[str, uuid.UUID]:
    """Give the fixture catalogue specifications and add CCTV and purifier products."""
    ids: dict[str, uuid.UUID] = {}
    async with world.app.state.db.session_factory() as session, session.begin():
        await session.execute(
            update(Product)
            .where(Product.id == world.products["kit"])
            .values(
                specifications={
                    "capacity_kw": 3,
                    "system_type": "On-grid",
                    "phase": "Single phase",
                    "panel_technology": "Mono PERC",
                }
            )
        )
        await session.execute(
            update(Product)
            .where(Product.id == world.products["panel"])
            .values(specifications={"capacity_kw": 0.54, "system_type": "Component"})
        )
        solar_id = (
            await session.execute(
                select(Category.id).where(
                    Category.organization_id == world.org_id, Category.slug == "solar"
                )
            )
        ).scalar_one()
        cctv = Category(organization_id=world.org_id, name="CCTV", slug="cctv")
        purifier = Category(organization_id=world.org_id, name="Water purifiers", slug="purifier")
        session.add_all([cctv, purifier])
        await session.flush()
        new: list[tuple[str, uuid.UUID, str, dict[str, Any], int, bool, int]] = [
            (
                "SOL-HY-5KW",
                solar_id,
                "325000",
                {"capacity_kw": 5, "system_type": "Hybrid", "phase": "Single phase"},
                2,
                True,
                60,
            ),
            (
                "SOL-HIDDEN",
                solar_id,
                "99000",
                {"capacity_kw": 3, "system_type": "On-grid"},
                1,
                False,
                60,
            ),
            (
                "CCTV-KIT-4",
                cctv.id,
                "24500",
                {
                    "channels": 4,
                    "resolution_mp": 2,
                    "night_vision": True,
                    "storage_tb": 1,
                    "remote_viewing": True,
                },
                3,
                True,
                12,
            ),
            (
                "RO-UV-8L",
                purifier.id,
                "16900",
                {"technology": "RO+UV", "storage_litres": 8, "max_tds_ppm": 2000},
                4,
                True,
                12,
            ),
            (
                "UV-7L",
                purifier.id,
                "9900",
                {"technology": "UV", "storage_litres": 7, "max_tds_ppm": 300},
                2,
                True,
                12,
            ),
        ]
        for sku, category_id, price, specs, stock, published, warranty in new:
            product = Product(
                organization_id=world.org_id,
                category_id=category_id,
                sku=sku,
                name=sku.title(),
                slug=sku.lower(),
                current_price=Decimal(price),
                tax_rate=Decimal("18.00"),
                is_published=published,
                warranty_months=warranty,
                specifications=specs,
            )
            session.add(product)
            await session.flush()
            session.add(
                StockLevel(
                    organization_id=world.org_id,
                    product_id=product.id,
                    location_id=world.location_id,
                    on_hand=stock,
                )
            )
            ids[sku] = product.id
    return ids


async def run(client: AsyncClient, category: str, inputs: dict[str, Any], **extra: Any) -> Any:
    return await client.post(f"{BASE}/{category}/runs", json={"inputs": inputs, **extra})


async def solar_run(client: AsyncClient, **extra: Any) -> dict[str, Any]:
    response = await run(client, "solar", SOLAR_300, **extra)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def skus(items: list[dict[str, Any]]) -> list[str]:
    return [i["sku"] for i in items]


class TestQuestionnaires:
    async def test_forms_for_the_categories_we_sell(self, world: World) -> None:
        await stock_catalogue(world)
        customer = await world.login("cust_a")
        response = await customer.get(f"{BASE}/questionnaires")
        assert response.status_code == 200, response.text
        forms = {f["category"]: f for f in response.json()}
        assert set(forms) == {"solar", "cctv", "purifier"}
        solar_keys = [q["key"] for q in forms["solar"]["questions"]]
        assert "monthly_units_kwh" in solar_keys
        assert ["monthly_units_kwh", "monthly_bill_inr"] in forms["solar"]["one_of"]
        phase = next(q for q in forms["solar"]["questions"] if q["key"] == "supply_phase")
        assert phase["required"] is True
        assert {o["value"] for o in phase["options"]} == {"single", "three"}

    async def test_only_categories_that_exist(self, world: World) -> None:
        sales = await world.login("sales")
        forms = (await sales.get(f"{BASE}/questionnaires")).json()
        assert [f["category"] for f in forms] == ["solar"]
        response = await run(
            sales, "cctv", {"premises_type": "home", "area_sqft": 900, "entry_points": 1}
        )
        assert (response.status_code, response.json()["code"]) == (404, "CATEGORY_NOT_FOUND")


class TestRuns:
    async def test_customer_gets_ranked_and_explained_products(self, world: World) -> None:
        await stock_catalogue(world)
        customer = await world.login("cust_a")
        body = await solar_run(customer)
        assert body["customer_id"] == str(world.customers["cust_a"])
        assert body["engine_version"] == rules.ENGINE_VERSION
        assert body["ruleset_version"] == rules.RULESET_VERSION
        derived = {d["key"]: d for d in body["derived"]}
        assert derived["required_kw"]["value"] == pytest.approx(2.96)
        assert skus(body["recommendations"]) == ["SOL-KIT-3KW"]
        top = body["recommendations"][0]
        assert top["rank"] == 1
        assert top["price"] == "185000.00"
        assert [f["key"] for f in top["factors"]] == list(rules.SOLAR_WEIGHTS)
        assert all(f["sentence"] for f in top["factors"])
        assert top["headline"]
        reasons = {e["sku"]: " ".join(e["reasons"]) for e in body["excluded"]}
        assert "Much bigger" in reasons["SOL-HY-5KW"]
        assert "single component" in reasons["SOL-PNL-540"]
        assert "Capacity is not listed" in reasons["SVC-INSTALL"]
        # unpublished products are never candidates
        assert "SOL-HIDDEN" not in reasons
        assert body["eligible_count"] == 1
        assert body["top_product_name"] == "Sol-Kit-3Kw"
        assert body["actions"] == ["request_quote"]
        assert body["nearest"] == []
        again = await customer.get(f"{BASE}/runs/{body['id']}")
        assert again.json()["recommendations"] == body["recommendations"]
        listed = (await customer.get(f"{BASE}/runs")).json()
        assert [r["id"] for r in listed["items"]] == [body["id"]]
        assert listed["items"][0]["top_score"] == top["total_score"]

    async def test_results_carry_installed_price_stock_attributes_and_weights(
        self, world: World
    ) -> None:
        await stock_catalogue(world)
        async with world.app.state.db.session_factory() as session, session.begin():
            await session.execute(
                update(Product)
                .where(Product.id == world.products["kit"])
                .values(installation_required=True, installation_charge=Decimal("8000"))
            )
        customer = await world.login("cust_a")
        body = await solar_run(customer)
        top = body["recommendations"][0]
        assert (top["price"], top["installation_charge"], top["installed_price"]) == (
            "185000.00",
            "8000.00",
            "193000.00",
        )
        assert (top["availability"], top["available_units"]) == ("in_stock", 5)
        attributes = {a["key"]: a["value"] for a in top["attributes"]}
        assert attributes["capacity_kw"] == "3 kW"
        assert attributes["phase"] == "Single phase"
        assert attributes["warranty"] == "5-year warranty"
        assert [w["key"] for w in body["weights"]] == list(rules.SOLAR_WEIGHTS)
        assert sum(w["weight"] for w in body["weights"]) == pytest.approx(1)
        assert body["config_source"] == "default"
        assert "not a probability" in body["score_note"]
        made_to_order = next(e for e in body["excluded"] if e["sku"] == "SVC-INSTALL")
        assert made_to_order["availability"] == "made_to_order"

    async def test_out_of_stock_products_are_left_out_with_the_reason(self, world: World) -> None:
        await stock_catalogue(world)
        async with world.app.state.db.session_factory() as session, session.begin():
            await session.execute(
                update(StockLevel)
                .where(StockLevel.product_id == world.products["kit"])
                .values(on_hand=0)
            )
        customer = await world.login("cust_a")
        body = await solar_run(customer)
        assert body["recommendations"] == []
        kit = next(e for e in body["excluded"] if e["sku"] == "SOL-KIT-3KW")
        assert kit["reasons"] == ["Out of stock right now"]
        assert kit["availability"] == "out_of_stock"
        assert "SOL-KIT-3KW" in skus(body["nearest"])

    async def test_an_organisation_can_tune_the_weights(self, world: World) -> None:
        await stock_catalogue(world)
        weights = {
            "capacity": 0.2,
            "budget": 0.4,
            "technology": 0.1,
            "warranty": 0.1,
            "brand": 0.1,
            "availability": 0.1,
        }
        async with world.app.state.db.session_factory() as session, session.begin():
            await session.execute(
                update(Organization)
                .where(Organization.id == world.org_id)
                .values(settings={"recommender": {"weights": {"solar": weights}}})
            )
        customer = await world.login("cust_a")
        body = await solar_run(customer)
        assert body["config_source"] == "organisation"
        assert {w["key"]: w["weight"] for w in body["weights"]} == weights
        factors = body["recommendations"][0]["factors"]
        assert {f["key"]: f["weight"] for f in factors} == weights

    async def test_cctv_and_purifier(self, world: World) -> None:
        await stock_catalogue(world)
        customer = await world.login("cust_a")
        cctv = await run(
            customer, "cctv", {"premises_type": "home", "area_sqft": 1200, "entry_points": 2}
        )
        assert cctv.status_code == 201, cctv.text
        assert {d["key"]: d["value"] for d in cctv.json()["derived"]}["cameras"] == 4
        assert skus(cctv.json()["recommendations"]) == ["CCTV-KIT-4"]
        water = await run(customer, "purifier", {"water_source": "borewell", "household_size": 4})
        body = water.json()
        assert skus(body["recommendations"]) == ["RO-UV-8L"]
        assert any("assumed" in a for a in body["assumptions"])
        assert "needs RO" in " ".join(
            next(e for e in body["excluded"] if e["sku"] == "UV-7L")["reasons"]
        )

    async def test_nothing_fits_shows_the_closest_options(self, world: World) -> None:
        await stock_catalogue(world)
        customer = await world.login("cust_a")
        response = await run(
            customer, "purifier", {"water_source": "borewell", "household_size": 4, "tds_ppm": 2800}
        )
        body = response.json()
        assert body["recommendations"] == []
        assert body["eligible_count"] == 0
        assert body["top_product_name"] is None
        # closest first: one reason (rated TDS) before two (needs RO, rated TDS)
        assert skus(body["nearest"]) == ["RO-UV-8L", "UV-7L"]

    async def test_answers_are_validated(self, world: World) -> None:
        await stock_catalogue(world)
        customer = await world.login("cust_a")
        cases: list[tuple[dict[str, Any], str]] = [
            ({"monthly_units_kwh": 300}, "inputs.supply_phase"),
            ({"supply_phase": "single"}, "inputs.monthly_units_kwh"),
            ({**SOLAR_300, "budget_inr": 150000.5}, "inputs.budget_inr"),
            ({**SOLAR_300, "colour": "blue"}, "inputs.colour"),
        ]
        for inputs, field in cases:
            response = await run(customer, "solar", inputs)
            assert response.status_code == 422, inputs
            body = response.json()
            assert body["code"] == "VALIDATION_ERROR"
            assert field in [e["field"] for e in body["errors"]], body
        unknown = await run(customer, "services", {})
        assert unknown.status_code == 422
        own_only = await run(
            customer, "solar", SOLAR_300, customer_id=str(world.customers["cust_b"])
        )
        assert (own_only.status_code, own_only.json()["code"]) == (422, "FIELD_NOT_ALLOWED")


class TestWhoSeesWhat:
    async def test_runs_are_private(self, world: World) -> None:
        await stock_catalogue(world)
        alice = await world.login("cust_a")
        mine = await solar_run(alice)
        bob = await world.login("cust_b")
        assert (await bob.get(f"{BASE}/runs/{mine['id']}")).status_code == 404
        assert (await bob.get(f"{BASE}/runs")).json()["items"] == []
        tech = await world.login("tech")
        assert (await tech.get(f"{BASE}/runs")).status_code == 403
        assert (await run(tech, "solar", SOLAR_300)).status_code == 403
        assert (await tech.get(f"{BASE}/questionnaires")).status_code == 403
        sales = await world.login("sales")
        # a customer's own run is not shared with sales until it becomes a quote request
        assert (await sales.get(f"{BASE}/runs/{mine['id']}")).status_code == 404
        admin = await world.login("admin")
        assert (await admin.get(f"{BASE}/runs/{mine['id']}")).status_code == 200

    async def test_staff_run_for_a_lead(self, world: World) -> None:
        await stock_catalogue(world)
        sales = await world.login("sales")
        lead = await new_lead(sales, assigned_to=str(world.users["sales"]))
        body = await solar_run(sales, lead_id=lead["id"])
        assert body["lead_id"] == lead["id"]
        assert body["lead_number"] == lead["lead_number"]
        assert body["customer_id"] == lead["customer_id"]
        assert body["created_by_name"] == "Sam Sales"
        assert set(body["actions"]) == {"start_quotation", "view_lead"}
        for_lead = (await sales.get(f"{BASE}/runs", params={"lead_id": lead["id"]})).json()
        assert [r["id"] for r in for_lead["items"]] == [body["id"]]
        # the lead is not theirs: another sales executive sees neither lead nor run
        sales2 = await world.login("sales2")
        assert (await sales2.get(f"{BASE}/runs/{body['id']}")).status_code == 404
        hidden = await solar_run_raw(sales2, lead_id=lead["id"])
        assert hidden.status_code == 404
        refused = await sales.post(f"{BASE}/runs/{body['id']}/request-quote", json={})
        assert (refused.status_code, refused.json()["code"]) == (403, "CUSTOMERS_ONLY")

    async def test_staff_run_for_a_customer(self, world: World) -> None:
        await stock_catalogue(world)
        admin = await world.login("admin")
        body = await solar_run(admin, customer_id=str(world.customers["cust_b"]))
        assert body["customer_name"] == "Bob Customer"
        assert body["actions"] == ["start_quotation"]
        missing = await solar_run_raw(admin, customer_id=str(uuid.uuid4()))
        assert (missing.status_code, missing.json()["code"]) == (404, "CUSTOMER_NOT_FOUND")
        lead = await new_lead(admin)
        mismatch = await solar_run_raw(
            admin, lead_id=lead["id"], customer_id=str(world.customers["cust_b"])
        )
        assert (mismatch.status_code, mismatch.json()["code"]) == (422, "CUSTOMER_MISMATCH")
        exploring = await solar_run(admin)
        assert exploring["customer_id"] is None
        assert exploring["actions"] == []


async def solar_run_raw(client: AsyncClient, **extra: Any) -> Any:
    return await run(client, "solar", SOLAR_300, **extra)


class TestQuoteRequests:
    async def test_request_creates_one_lead_for_sales(self, world: World) -> None:
        await stock_catalogue(world)
        customer = await world.login("cust_a")
        body = await solar_run(customer)
        url = f"{BASE}/runs/{body['id']}/request-quote"
        response = await customer.post(url, json={"notes": "Please call after 6 pm"})
        assert response.status_code == 200, response.text
        requested = response.json()
        assert requested["lead_id"] is not None
        assert requested["quote_requested_at"] is not None
        assert requested["actions"] == []
        repeat = await customer.post(url, json={})
        assert repeat.json()["lead_id"] == requested["lead_id"]

        sales = await world.login("sales")
        lead = (await sales.get(f"/api/v1/leads/{requested['lead_id']}")).json()
        assert lead["source"] == "recommendation"
        assert lead["status"] == "new"
        assert lead["assigned_to"] is None
        assert lead["estimated_value"] == "185000.00"
        assert lead["customer_id"] == str(world.customers["cust_a"])
        assert "first choice" in lead["activities"][0]["summary"]
        assert "6 pm" in lead["activities"][0]["summary"]
        reasons = {r["label"] for r in lead["score_reasons"]}
        assert "Came through the recommendation wizard" in reasons
        alerts = (await sales.get("/api/v1/notifications")).json()["items"]
        assert any(a["kind"] == "quote_requested" for a in alerts)
        # once it is a request, sales can open the run from the lead
        assert (await sales.get(f"{BASE}/runs/{body['id']}")).status_code == 200

        # a second request in the same category joins the open lead
        second = await solar_run(customer)
        joined = await customer.post(f"{BASE}/runs/{second['id']}/request-quote", json={})
        assert joined.json()["lead_id"] == requested["lead_id"]
        lead = (await sales.get(f"/api/v1/leads/{requested['lead_id']}")).json()
        assert [a["type"] for a in lead["activities"]][:2] == ["note", "created"]

    async def test_a_request_is_possible_when_nothing_fits(self, world: World) -> None:
        await stock_catalogue(world)
        customer = await world.login("cust_a")
        response = await run(
            customer, "purifier", {"water_source": "borewell", "household_size": 4, "tds_ppm": 2800}
        )
        run_id = response.json()["id"]
        requested = await customer.post(f"{BASE}/runs/{run_id}/request-quote", json={})
        assert requested.status_code == 200, requested.text
        admin = await world.login("admin")
        lead = (await admin.get(f"/api/v1/leads/{requested.json()['lead_id']}")).json()
        assert lead["estimated_value"] is None
        assert "no exact match" in lead["activities"][0]["summary"]

    async def test_others_cannot_request_for_my_run(self, world: World) -> None:
        await stock_catalogue(world)
        alice = await world.login("cust_a")
        mine = await solar_run(alice)
        bob = await world.login("cust_b")
        response = await bob.post(f"{BASE}/runs/{mine['id']}/request-quote", json={})
        assert response.status_code == 404


class TestOutcomes:
    """A quotation can name the recommendation it was prepared from; the reports then show
    where the quoted product stood in that ranking."""

    async def test_quotation_from_a_recommendation(self, world: World) -> None:
        await stock_catalogue(world)
        sales = await world.login("sales")
        lead = await new_lead(sales, assigned_to=str(world.users["sales"]))
        body = await solar_run(sales, lead_id=lead["id"])
        top = body["recommendations"][0]
        payload = {
            "customer_id": lead["customer_id"],
            "lead_id": lead["id"],
            "recommendation_run_id": body["id"],
            "items": [{"product_id": top["product_id"], "quantity": "1"}],
        }
        created = await sales.post("/api/v1/quotations", json=payload)
        assert created.status_code == 201, created.text
        assert created.json()["recommendation_run_id"] == body["id"]

        mismatch = await sales.post(
            "/api/v1/quotations",
            json={**payload, "customer_id": str(world.customers["cust_b"]), "lead_id": None},
        )
        assert (mismatch.status_code, mismatch.json()["code"]) == (
            422,
            "RECOMMENDATION_CUSTOMER_MISMATCH",
        )
        unknown = await sales.post(
            "/api/v1/quotations", json={**payload, "recommendation_run_id": str(uuid.uuid4())}
        )
        assert (unknown.status_code, unknown.json()["code"]) == (404, "RECOMMENDATION_NOT_FOUND")
        sales2 = await world.login("sales2")
        hidden = await sales2.post(
            "/api/v1/quotations",
            json={**payload, "customer_id": lead["customer_id"], "lead_id": None},
        )
        assert hidden.status_code == 404

        admin = await world.login("admin")
        report = (await admin.get("/api/v1/reports/overview")).json()["recommendations"]
        assert report["quotations_from_runs"] == 1
        assert (report["quoted_first_choice"], report["quoted_top_three"]) == (1, 1)
        assert report["first_choice_rate"] == 1.0
        assert report["orders_from_runs"] == 0


SETTINGS = f"{BASE}/settings"
PRICE_FIRST = {
    "capacity": 0.1,
    "budget": 0.6,
    "technology": 0.1,
    "warranty": 0.1,
    "brand": 0.0,
    "availability": 0.1,
}


class TestScoringSettings:
    async def test_admins_see_and_change_the_weights(self, world: World) -> None:
        await stock_catalogue(world)
        admin = await world.login("admin")
        current = (await admin.get(SETTINGS)).json()
        solar = next(c for c in current["categories"] if c["category"] == "solar")
        assert solar["customised"] is False
        assert {f["key"]: f["weight"] for f in solar["factors"]} == rules.SOLAR_WEIGHTS
        assert current["exclude_out_of_stock"] is True

        saved = await admin.put(
            SETTINGS,
            json={"weights": {"solar": PRICE_FIRST}, "exclude_out_of_stock": False},
        )
        assert saved.status_code == 200, saved.text
        body = saved.json()
        solar = next(c for c in body["categories"] if c["category"] == "solar")
        assert solar["customised"] is True
        assert {f["key"]: f["weight"] for f in solar["factors"]} == PRICE_FIRST
        assert next(c for c in body["categories"] if c["category"] == "cctv")["customised"] is False
        assert body["exclude_out_of_stock"] is False

        customer = await world.login("cust_a")
        run_body = await solar_run(customer)
        assert run_body["config_source"] == "organisation"
        assert {w["key"]: w["weight"] for w in run_body["weights"]} == PRICE_FIRST

        # back to the defaults: nothing custom is stored, runs say "default" again
        reset = await admin.put(
            SETTINGS,
            json={"weights": {"solar": rules.SOLAR_WEIGHTS}, "exclude_out_of_stock": True},
        )
        assert reset.status_code == 200
        assert (await solar_run(customer))["config_source"] == "default"
        # earlier runs keep the weights they used
        again = (await customer.get(f"{BASE}/runs/{run_body['id']}")).json()
        assert {w["key"]: w["weight"] for w in again["weights"]} == PRICE_FIRST

    async def test_invalid_weights_are_refused(self, world: World) -> None:
        admin = await world.login("admin")
        for weights, field in (
            ({"solar": {**PRICE_FIRST, "budget": 0.9}}, "weights.solar"),
            ({"solar": {"capacity": 1.0}}, "weights.solar"),
            ({"garden": {"x": 1.0}}, "weights.garden"),
        ):
            response = await admin.put(
                SETTINGS, json={"weights": weights, "exclude_out_of_stock": True}
            )
            assert response.status_code == 422, weights
            assert [e["field"] for e in response.json()["errors"]] == [field]

    async def test_only_catalogue_managers(self, world: World) -> None:
        for who in ("sales", "tech", "cust_a"):
            client = await world.login(who)
            assert (await client.get(SETTINGS)).status_code == 403
            refused = await client.put(SETTINGS, json={"weights": {}, "exclude_out_of_stock": True})
            assert refused.status_code == 403
