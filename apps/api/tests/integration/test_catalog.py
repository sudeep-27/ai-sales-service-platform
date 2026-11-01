"""Catalogue workflows: specification schemas, products, images, search and permissions."""

from __future__ import annotations

from typing import Any

import pytest
from httpx import AsyncClient

from tests.fixtures import World

pytestmark = pytest.mark.db

CCTV_SCHEMA: list[dict[str, Any]] = [
    {"key": "channels", "label": "Channels", "type": "number", "filterable": True},
    {
        "key": "resolution_mp",
        "label": "Resolution",
        "type": "number",
        "unit": "MP",
        "required": True,
        "filterable": True,
    },
    {"key": "night_vision", "label": "Night vision", "type": "boolean", "filterable": True},
    {"key": "lens", "label": "Lens", "type": "select", "options": ["2.8 mm", "3.6 mm"]},
]


async def make_category(admin: AsyncClient, slug: str = "cctv") -> dict[str, Any]:
    response = await admin.post(
        "/api/v1/catalog/categories",
        json={"name": slug.upper(), "slug": slug, "spec_schema": CCTV_SCHEMA},
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def camera(category_id: str, sku: str, price: str, **overrides: Any) -> dict[str, Any]:
    return {
        "category_id": category_id,
        "sku": sku,
        "name": f"Camera {sku}",
        "slug": sku.lower(),
        "current_price": price,
        "tax_rate": "18.00",
        "is_published": True,
        "specifications": {"channels": 1, "resolution_mp": 2, "night_vision": True},
        **overrides,
    }


async def create(admin: AsyncClient, payload: dict[str, Any]) -> dict[str, Any]:
    response = await admin.post("/api/v1/catalog/products", json=payload)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


class TestCategories:
    async def test_schema_is_validated(self, world: World) -> None:
        admin = await world.login("admin")
        bad_schemas = [
            [
                {"key": "a", "label": "A", "type": "number"},
                {"key": "a", "label": "B", "type": "text"},
            ],
            [{"key": "lens", "label": "Lens", "type": "select"}],  # no options
            [{"key": "colour", "label": "Colour", "type": "text", "unit": "cm"}],
            [{"key": "Bad Key", "label": "X", "type": "text"}],
            [{"key": "x", "label": "X", "type": "colour"}],
        ]
        for schema in bad_schemas:
            response = await admin.post(
                "/api/v1/catalog/categories",
                json={"name": "Thing", "slug": "thing", "spec_schema": schema},
            )
            assert response.status_code == 422, schema

    async def test_public_list_hides_inactive(self, world: World) -> None:
        admin = await world.login("admin")
        category = await make_category(admin)
        hidden = await admin.patch(
            f"/api/v1/catalog/categories/{category['id']}", json={"is_active": False}
        )
        assert hidden.status_code == 200
        public = await world.anonymous().get("/api/v1/catalog/categories")
        assert category["id"] not in [c["id"] for c in public.json()]
        managed = await admin.get("/api/v1/catalog/categories?include_inactive=true")
        assert category["id"] in [c["id"] for c in managed.json()]

    async def test_schema_change_cannot_break_existing_products(self, world: World) -> None:
        admin = await world.login("admin")
        category = await make_category(admin)
        await create(admin, camera(category["id"], "CAM-1", "1000.00"))
        stricter = [
            *CCTV_SCHEMA,
            {"key": "ip_rating", "label": "IP rating", "type": "text", "required": True},
        ]
        response = await admin.patch(
            f"/api/v1/catalog/categories/{category['id']}", json={"spec_schema": stricter}
        )
        assert response.status_code == 409
        assert response.json()["code"] == "SCHEMA_IN_USE"
        optional = [*CCTV_SCHEMA, {"key": "ip_rating", "label": "IP rating", "type": "text"}]
        response = await admin.patch(
            f"/api/v1/catalog/categories/{category['id']}", json={"spec_schema": optional}
        )
        assert response.status_code == 200


class TestProductWrites:
    async def test_specifications_are_validated_against_the_category(self, world: World) -> None:
        admin = await world.login("admin")
        category = await make_category(admin)
        cases = {
            "unknown attribute": {"resolution_mp": 2, "colour": "white"},
            "missing required": {"channels": 4},
            "number as text": {"resolution_mp": "2"},
            "boolean as text": {"resolution_mp": 2, "night_vision": "yes"},
            "unknown option": {"resolution_mp": 2, "lens": "12 mm"},
        }
        for label, specs in cases.items():
            response = await admin.post(
                "/api/v1/catalog/products",
                json=camera(category["id"], "CAM-BAD", "10.00", specifications=specs),
            )
            assert response.status_code == 422, label
            body = response.json()
            assert body["code"] == "INVALID_SPECIFICATIONS", label
            assert all(e["field"].startswith("specifications.") for e in body["errors"]), label

    async def test_product_with_images_and_installation(self, world: World) -> None:
        admin = await world.login("admin")
        category = await make_category(admin)
        product = await create(
            admin,
            camera(
                category["id"],
                "CAM-IMG",
                "2400.00",
                warranty_months=24,
                installation_required=True,
                installation_charge="500.00",
                installation_notes="Needs a power point within 2 m.",
                images=[
                    {"url": "https://cdn.example/cam-front.jpg", "alt_text": "Front view"},
                    {"url": "https://cdn.example/cam-side.jpg", "alt_text": "Side view"},
                ],
            ),
        )
        detail = (await world.anonymous().get(f"/api/v1/catalog/products/{product['slug']}")).json()
        assert [i["alt_text"] for i in detail["images"]] == ["Front view", "Side view"]
        assert detail["installation_charge"] == "500.00"
        assert detail["warranty_months"] == 24
        assert detail["category"]["slug"] == "cctv"
        assert detail["stock"] is None  # the public never sees stock figures

    async def test_unsafe_images_are_rejected(self, world: World) -> None:
        admin = await world.login("admin")
        category = await make_category(admin)
        for images in (
            [{"url": "http://insecure.example/a.jpg", "alt_text": "A"}],
            [{"url": "javascript:alert(1)", "alt_text": "A"}],
            [{"url": "https://cdn.example/a.jpg", "alt_text": ""}],
            [{"url": f"https://cdn.example/{i}.jpg", "alt_text": "A"} for i in range(9)],
        ):
            response = await admin.post(
                "/api/v1/catalog/products",
                json=camera(category["id"], "CAM-X", "1.00", images=images),
            )
            assert response.status_code == 422, images

    async def test_negative_money_rejected(self, world: World) -> None:
        admin = await world.login("admin")
        category = await make_category(admin)
        for override in ({"current_price": "-1.00"}, {"installation_charge": "-5.00"}):
            response = await admin.post(
                "/api/v1/catalog/products",
                json=camera(category["id"], "CAM-NEG", "1.00", **override),
            )
            assert response.status_code == 422, override

    async def test_update_uses_optimistic_locking_and_revalidates(self, world: World) -> None:
        admin = await world.login("admin")
        category = await make_category(admin)
        product = await create(admin, camera(category["id"], "CAM-UPD", "100.00"))
        url = f"/api/v1/catalog/products/{product['id']}"

        ok = await admin.patch(url, json={"version": 1, "name": "Renamed camera", "brand": None})
        assert ok.status_code == 200
        assert ok.json()["version"] == 2
        stale = await admin.patch(url, json={"version": 1, "name": "Lost update"})
        assert stale.status_code == 409
        assert stale.json()["code"] == "VERSION_CONFLICT"
        bad_specs = await admin.patch(url, json={"version": 2, "specifications": {"channels": 2}})
        assert bad_specs.status_code == 422
        cleared = await admin.patch(url, json={"version": 2, "name": None})
        assert cleared.status_code == 422
        assert cleared.json()["code"] == "FIELD_REQUIRED"
        # moving to a category without these attributes fails validation
        solar = (await admin.get("/api/v1/catalog/categories")).json()
        solar_id = next(c["id"] for c in solar if c["slug"] == "solar")
        moved = await admin.patch(url, json={"version": 2, "category_id": solar_id})
        assert moved.status_code == 422

    async def test_duplicate_sku_or_slug(self, world: World) -> None:
        admin = await world.login("admin")
        category = await make_category(admin)
        await create(admin, camera(category["id"], "CAM-DUP", "1.00"))
        again = await admin.post(
            "/api/v1/catalog/products", json=camera(category["id"], "CAM-DUP", "1.00", slug="other")
        )
        assert again.status_code == 409
        assert again.json()["code"] == "SKU_TAKEN"
        slug = await admin.post(
            "/api/v1/catalog/products",
            json=camera(category["id"], "CAM-NEW", "1.00", slug="cam-dup"),
        )
        assert slug.status_code == 409
        assert slug.json()["code"] == "SLUG_TAKEN"

    async def test_archive_hides_from_public_and_restores(self, world: World) -> None:
        admin = await world.login("admin")
        pid = world.products["kit"]
        archived = await admin.post(f"/api/v1/catalog/products/{pid}/archive")
        assert archived.status_code == 200
        assert archived.json()["is_published"] is False
        again = await admin.post(f"/api/v1/catalog/products/{pid}/archive")
        assert again.status_code == 409
        anon = world.anonymous()
        assert (await anon.get(f"/api/v1/catalog/products/{pid}")).status_code == 404
        ids = [p["id"] for p in (await anon.get("/api/v1/catalog/products")).json()["items"]]
        assert str(pid) not in ids
        restored = await admin.post(f"/api/v1/catalog/products/{pid}/restore")
        assert restored.status_code == 200
        assert restored.json()["archived_at"] is None

    async def test_price_history_is_recorded(self, world: World) -> None:
        admin = await world.login("admin")
        pid = world.products["panel"]
        await admin.patch(
            f"/api/v1/catalog/products/{pid}/price",
            json={"current_price": "15000.00", "tax_rate": "12.00", "version": 1},
        )
        history = (await admin.get(f"/api/v1/catalog/products/{pid}/price-history")).json()
        assert [h["price"] for h in history] == ["15000.00", "14500.00"]
        assert history[0]["changed_by_name"] == "Ada Admin"
        sales = await world.login("sales")
        assert (await sales.get(f"/api/v1/catalog/products/{pid}/price-history")).status_code == 403

    @pytest.mark.parametrize("who", ["sales", "tech", "cust_a"])
    async def test_only_catalogue_managers_write(self, world: World, who: str) -> None:
        client = await world.login(who)
        pid = world.products["kit"]
        assert (
            await client.patch(f"/api/v1/catalog/products/{pid}", json={"version": 1, "name": "X"})
        ).status_code == 403
        assert (await client.post(f"/api/v1/catalog/products/{pid}/archive")).status_code == 403


class TestProductReads:
    async def _cameras(self, world: World) -> tuple[AsyncClient, dict[str, Any]]:
        admin = await world.login("admin")
        category = await make_category(admin)
        cid = category["id"]
        await create(admin, camera(cid, "CAM-A", "1000.00"))
        await create(
            admin,
            camera(
                cid,
                "CAM-B",
                "3000.00",
                specifications={"channels": 8, "resolution_mp": 4, "night_vision": False},
            ),
        )
        await create(
            admin,
            camera(
                cid,
                "CAM-C",
                "2000.00",
                specifications={"channels": 4, "resolution_mp": 5, "night_vision": True},
            ),
        )
        await create(admin, camera(cid, "CAM-DRAFT", "500.00", is_published=False))
        return admin, category

    async def test_search_filter_sort_and_paginate(self, world: World) -> None:
        _, category = await self._cameras(world)
        anon = world.anonymous()
        base = f"/api/v1/catalog/products?category_id={category['id']}"

        listed = (await anon.get(f"{base}&sort=-price")).json()
        assert [p["sku"] for p in listed["items"]] == ["CAM-B", "CAM-C", "CAM-A"]  # no draft
        assert listed["total"] == 3

        page2 = (await anon.get(f"{base}&sort=price&page=2&page_size=2")).json()
        assert [p["sku"] for p in page2["items"]] == ["CAM-B"]
        assert (page2["total"], page2["page"], page2["page_size"]) == (3, 2, 2)

        priced = (await anon.get(f"{base}&min_price=1500&max_price=2500")).json()
        assert [p["sku"] for p in priced["items"]] == ["CAM-C"]

        searched = (await anon.get("/api/v1/catalog/products?q=cam-a")).json()
        assert [p["sku"] for p in searched["items"]] == ["CAM-A"]
        wildcard = (await anon.get("/api/v1/catalog/products?q=%25")).json()
        assert wildcard["total"] == 0  # '%' is matched literally, not as "everything"

    async def test_specification_filters(self, world: World) -> None:
        _, category = await self._cameras(world)
        anon = world.anonymous()
        base = f"/api/v1/catalog/products?category_id={category['id']}"
        sharp = (await anon.get(f"{base}&spec.resolution_mp.min=4")).json()
        assert sorted(p["sku"] for p in sharp["items"]) == ["CAM-B", "CAM-C"]
        dark = (await anon.get(f"{base}&spec.night_vision=true")).json()
        assert sorted(p["sku"] for p in dark["items"]) == ["CAM-A", "CAM-C"]
        both = (await anon.get(f"{base}&spec.night_vision=true&spec.channels.max=2")).json()
        assert [p["sku"] for p in both["items"]] == ["CAM-A"]

        for bad in (
            "/api/v1/catalog/products?spec.channels.min=2",  # no category chosen
            f"{base}&spec.lens=2.8 mm",  # not filterable
            f"{base}&spec.channels=4",  # numbers need .min/.max
            f"{base}&spec.channels.min=lots",
            f"{base}&spec.night_vision=maybe",
            f"{base}&min_price=500&max_price=100",
        ):
            response = await anon.get(bad)
            assert response.status_code == 422, bad

    async def test_drafts_visible_only_to_catalogue_managers(self, world: World) -> None:
        admin, _ = await self._cameras(world)
        draft_url = "/api/v1/catalog/products/cam-draft"
        assert (await admin.get(draft_url)).status_code == 200
        for who in ("sales", "cust_a"):
            client = await world.login(who)
            assert (await client.get(draft_url)).status_code == 404
        assert (await world.anonymous().get(draft_url)).status_code == 404
        drafts = (await admin.get("/api/v1/catalog/products?status=draft")).json()
        assert [p["sku"] for p in drafts["items"]] == ["CAM-DRAFT"]
        # a non-manager asking for drafts still only gets published products
        sales = await world.login("sales")
        forced = (await sales.get("/api/v1/catalog/products?status=draft")).json()
        assert all(p["is_published"] for p in forced["items"])

    async def test_stock_figures_only_for_inventory_readers(self, world: World) -> None:
        url = f"/api/v1/catalog/products/{world.products['kit']}"
        public = (await world.anonymous().get(url)).json()
        assert public["in_stock"] is True
        assert public["stock"] is None
        customer = (await (await world.login("cust_a")).get(url)).json()
        assert customer["stock"] is None
        tech = (await (await world.login("tech")).get(url)).json()
        assert tech["stock"]["available"] == 5
        listing = (await world.anonymous().get("/api/v1/catalog/products")).json()
        assert all(p["available"] is None for p in listing["items"])
        service = next(p for p in listing["items"] if p["sku"] == "SVC-INSTALL")
        assert service["in_stock"] is None  # services are not stock items

    async def test_in_stock_filter(self, world: World) -> None:
        admin = await world.login("admin")
        await admin.post(
            "/api/v1/inventory/adjustments",
            json={
                "product_id": str(world.products["panel"]),
                "location_id": str(world.location_id),
                "quantity": -1,
                "reason": "Damaged in storage",
            },
        )
        anon = world.anonymous()
        available = (await anon.get("/api/v1/catalog/products?in_stock=true")).json()
        assert sorted(p["sku"] for p in available["items"]) == ["SOL-KIT-3KW", "SVC-INSTALL"]
        out = (await anon.get("/api/v1/catalog/products?in_stock=false")).json()
        assert [p["sku"] for p in out["items"]] == ["SOL-PNL-540"]
