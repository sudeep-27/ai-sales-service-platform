"""Quotation workflow (Prompt 5, step 3): server-side pricing, editing drafts, approval,
revisions, expiry, listing, per-user actions and notifications."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.timeutil import today_ist
from app.engagement.models import OutboxMessage
from app.sales import service as sales_service
from tests.fixtures import World
from tests.integration.test_sales import create_quote, sent_quote

pytestmark = pytest.mark.db

Q = "/api/v1/quotations"


def line(
    world: World, product: str = "kit", quantity: str = "1", discount: str = "0"
) -> dict[str, str]:
    return {
        "product_id": str(world.products[product]),
        "quantity": quantity,
        "discount_percent": discount,
    }


def move_clock(monkeypatch: pytest.MonkeyPatch, days: int) -> None:
    """Pretend `days` have passed (validity dates are frozen once a quotation is sent)."""
    later = today_ist() + timedelta(days=days)
    monkeypatch.setattr(sales_service, "today_ist", lambda: later)


async def unread(client: AsyncClient, kind: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = (await client.get("/api/v1/notifications")).json()["items"]
    return [n for n in items if n["kind"] == kind]


class TestServerSidePricing:
    async def test_preview_matches_saved_totals_and_writes_nothing(self, world: World) -> None:
        sales = await world.login("sales")
        lines = [line(world, "kit", "1", "5"), line(world, "service", "2")]
        preview = await sales.post(f"{Q}/preview", json={"items": lines})
        assert preview.status_code == 200, preview.text
        body = preview.json()
        # kit: 185000 - 5% = 175750 + 12% = 196840; service: 2 x 5000 + 18% = 11800
        assert [i["line_total"] for i in body["items"]] == ["196840.00", "11800.00"]
        assert body["grand_total"] == "208640.00"
        assert body["discount_requires_approval"] is False
        assert body["discount_limit_percent"] == "10.00"
        assert (await sales.get(Q)).json()["total"] == 0

        saved = await create_quote(sales, world, items=lines)
        assert saved["grand_total"] == body["grand_total"]
        assert saved["subtotal"] == body["subtotal"]

    async def test_clients_cannot_supply_prices_or_totals(self, world: World) -> None:
        sales = await world.login("sales")
        tampered = {**line(world), "unit_price": "1.00"}
        for path, payload in [
            (f"{Q}/preview", {"items": [tampered]}),
            (
                Q,
                {"customer_id": str(world.customers["cust_a"]), "items": [tampered]},
            ),
            (
                Q,
                {
                    "customer_id": str(world.customers["cust_a"]),
                    "items": [line(world)],
                    "grand_total": "1.00",
                },
            ),
        ]:
            response = await sales.post(path, json=payload)
            assert response.status_code == 422, (path, response.text)

    async def test_preview_flags_discounts_needing_approval(self, world: World) -> None:
        sales = await world.login("sales")
        body = (
            await sales.post(f"{Q}/preview", json={"items": [line(world, discount="12.5")]})
        ).json()
        assert body["discount_requires_approval"] is True
        assert body["items"][0]["exceeds_discount_limit"] is True

    async def test_preview_rejects_unavailable_products_and_wrong_roles(self, world: World) -> None:
        admin = await world.login("admin")
        archived = await admin.post(f"/api/v1/catalog/products/{world.products['panel']}/archive")
        assert archived.status_code == 200, archived.text
        sales = await world.login("sales")
        response = await sales.post(f"{Q}/preview", json={"items": [line(world, "panel")]})
        assert response.status_code == 404
        assert response.json()["code"] == "PRODUCT_UNAVAILABLE"
        for who in ("cust_a", "tech"):
            client = await world.login(who)
            denied = await client.post(f"{Q}/preview", json={"items": [line(world)]})
            assert denied.status_code == 403


class TestEditingDrafts:
    async def test_edit_replaces_lines_and_recalculates(self, world: World) -> None:
        sales = await world.login("sales")
        quote = await create_quote(sales, world)
        valid_until = str(today_ist() + timedelta(days=10))
        response = await sales.patch(
            f"{Q}/{quote['id']}",
            json={
                "version": quote["version"],
                "valid_until": valid_until,
                "notes": "Includes mounting structure",
                "items": [line(world, "panel", "2"), line(world, "service", "1")],
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert [i["sku_snapshot"] for i in body["items"]] == ["SOL-PNL-540", "SVC-INSTALL"]
        assert [i["line_no"] for i in body["items"]] == [1, 2]
        # 2 x 14500 + 12% = 32480; 5000 + 18% = 5900
        assert body["grand_total"] == "38380.00"
        assert body["valid_until"] == valid_until
        assert body["notes"] == "Includes mounting structure"
        assert body["version"] == quote["version"] + 1

    async def test_stale_edit_is_rejected(self, world: World) -> None:
        sales = await world.login("sales")
        quote = await create_quote(sales, world)
        payload = {"version": quote["version"], "items": [line(world, quantity="2")]}
        assert (await sales.patch(f"{Q}/{quote['id']}", json=payload)).status_code == 200
        stale = await sales.patch(f"{Q}/{quote['id']}", json=payload)
        assert stale.status_code == 409
        assert stale.json()["code"] == "VERSION_CONFLICT"

    async def test_sent_quotations_cannot_be_edited(self, world: World) -> None:
        sales, quote = await sent_quote(world)
        response = await sales.patch(
            f"{Q}/{quote['id']}", json={"version": quote["version"], "items": [line(world)]}
        )
        assert response.status_code == 409
        assert response.json()["code"] == "QUOTE_NOT_DRAFT"

    async def test_only_the_owner_or_an_admin_can_edit(self, world: World) -> None:
        sales = await world.login("sales")
        quote = await create_quote(sales, world)
        payload = {"version": quote["version"], "items": [line(world, quantity="3")]}
        other = await world.login("sales2")
        assert (await other.patch(f"{Q}/{quote['id']}", json=payload)).status_code == 404
        customer = await world.login("cust_a")
        assert (await customer.patch(f"{Q}/{quote['id']}", json=payload)).status_code == 403
        admin = await world.login("admin")
        assert (await admin.patch(f"{Q}/{quote['id']}", json=payload)).status_code == 200

    async def test_edit_validation(self, world: World) -> None:
        sales = await world.login("sales")
        quote = await create_quote(sales, world)
        url = f"{Q}/{quote['id']}"
        assert (
            await sales.patch(url, json={"version": quote["version"], "items": []})
        ).status_code == 422
        past = await sales.patch(
            url,
            json={
                "version": quote["version"],
                "valid_until": str(today_ist() - timedelta(days=1)),
                "items": [line(world)],
            },
        )
        assert past.status_code == 422

    async def test_raising_a_discount_requires_approval_again(self, world: World) -> None:
        sales = await world.login("sales")
        quote = await create_quote(sales, world)
        edited = await sales.patch(
            f"{Q}/{quote['id']}",
            json={"version": quote["version"], "items": [line(world, discount="20")]},
        )
        assert edited.json()["discount_requires_approval"] is True
        assert edited.json()["actions"] == ["edit", "submit_approval"]


class TestApprovalRoundTrip:
    async def test_return_to_draft_drops_the_approval(self, world: World) -> None:
        sales = await world.login("sales")
        admin = await world.login("admin")
        quote = await create_quote(sales, world, items=[line(world, discount="20")])
        url = f"{Q}/{quote['id']}"
        await sales.post(f"{url}/submit-approval")
        approved = (await admin.post(f"{url}/approve")).json()
        assert approved["status"] == "approved"
        assert approved["approved_by_name"] == "Ada Admin"

        back = await sales.post(f"{url}/return-to-draft")
        assert back.status_code == 200, back.text
        assert back.json()["status"] == "draft"
        assert back.json()["approved_at"] is None
        blocked = await sales.post(f"{url}/send")
        assert blocked.json()["code"] == "APPROVAL_REQUIRED"

    async def test_approval_notifications(self, world: World) -> None:
        sales = await world.login("sales")
        admin = await world.login("admin")
        quote = await create_quote(sales, world, items=[line(world, discount="20")])
        await sales.post(f"{Q}/{quote['id']}/submit-approval")
        requests = await unread(admin, "quotation_approval")
        assert len(requests) == 1
        assert requests[0]["link"] == f"/app/quotations/{quote['id']}"
        await admin.post(f"{Q}/{quote['id']}/approve")
        assert len(await unread(sales, "quotation_approved")) == 1


class TestRevisions:
    async def test_revision_keeps_number_and_supersedes_on_send(self, world: World) -> None:
        sales, first = await sent_quote(world)
        revised = await sales.post(f"{Q}/{first['id']}/revise")
        assert revised.status_code == 201, revised.text
        second = revised.json()
        assert second["quotation_number"] == first["quotation_number"]
        assert (second["revision"], second["status"]) == (2, "draft")
        assert second["parent_quotation_id"] == first["id"]
        assert [r["revision"] for r in second["revisions"]] == [1, 2]

        # Until the revision is sent, the customer still has (and can accept) revision 1.
        alice = await world.login("cust_a")
        assert (await alice.get(f"{Q}/{second['id']}")).status_code == 404
        assert (await alice.get(f"{Q}/{first['id']}")).json()["actions"] == ["accept", "reject"]

        sent = await sales.post(f"{Q}/{second['id']}/send")
        assert sent.status_code == 200, sent.text
        old = (await sales.get(f"{Q}/{first['id']}")).json()
        assert old["status"] == "superseded"
        accept_old = await alice.post(f"{Q}/{first['id']}/accept")
        assert accept_old.status_code == 409
        # The customer can still open the old revision (read-only) and find the new one.
        seen_old = (await alice.get(f"{Q}/{first['id']}")).json()
        assert (seen_old["status"], seen_old["actions"]) == ("superseded", [])
        assert [r["revision"] for r in seen_old["revisions"]] == [1, 2]
        accept_new = await alice.post(f"{Q}/{second['id']}/accept")
        assert accept_new.status_code == 201, accept_new.text

    async def test_revision_is_priced_from_todays_catalogue(self, world: World) -> None:
        sales, first = await sent_quote(world)
        admin = await world.login("admin")
        reprice = await admin.patch(
            f"/api/v1/catalog/products/{world.products['kit']}/price",
            json={"current_price": "175000.00", "tax_rate": "12.00", "version": 1},
        )
        assert reprice.status_code == 200, reprice.text
        second = (await sales.post(f"{Q}/{first['id']}/revise")).json()
        assert first["items"][0]["unit_price"] == "185000.00"
        assert second["items"][0]["unit_price"] == "175000.00"
        assert second["items"][0]["discount_percent"] == first["items"][0]["discount_percent"]

    async def test_one_revision_at_a_time_and_only_from_the_latest(self, world: World) -> None:
        sales, first = await sent_quote(world)
        second = (await sales.post(f"{Q}/{first['id']}/revise")).json()
        again = await sales.post(f"{Q}/{first['id']}/revise")
        assert again.status_code == 409
        assert again.json()["code"] == "REVISION_IN_PROGRESS"
        await sales.post(f"{Q}/{second['id']}/send")
        from_old = await sales.post(f"{Q}/{first['id']}/revise")
        assert from_old.status_code == 409
        assert from_old.json()["code"] == "NOT_LATEST_REVISION"

    async def test_drafts_and_converted_quotations_cannot_be_revised(self, world: World) -> None:
        sales = await world.login("sales")
        draft = await create_quote(sales, world)
        assert (await sales.post(f"{Q}/{draft['id']}/revise")).status_code == 409
        _, sent = await sent_quote(world)
        alice = await world.login("cust_a")
        assert (await alice.post(f"{Q}/{sent['id']}/accept")).status_code == 201
        converted = await sales.post(f"{Q}/{sent['id']}/revise")
        assert converted.status_code == 409
        assert converted.json()["code"] == "QUOTE_ALREADY_CONVERTED"

    async def test_rejected_and_expired_quotations_can_be_revised(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sales, rejected = await sent_quote(world)
        alice = await world.login("cust_a")
        await alice.post(f"{Q}/{rejected['id']}/reject", json={"reason": "Over budget"})
        assert (await sales.post(f"{Q}/{rejected['id']}/revise")).status_code == 201

        _, expiring = await sent_quote(world)
        move_clock(monkeypatch, 60)
        detail = (await sales.get(f"{Q}/{expiring['id']}")).json()
        assert detail["is_expired"] is True
        assert "revise" in detail["actions"]
        assert "accept" not in (await alice.get(f"{Q}/{expiring['id']}")).json()["actions"]
        revised = await sales.post(f"{Q}/{expiring['id']}/revise")
        assert revised.status_code == 201
        assert revised.json()["valid_until"] > str(today_ist() + timedelta(days=60))

    async def test_other_salespeople_cannot_revise(self, world: World) -> None:
        _, quote = await sent_quote(world)
        other = await world.login("sales2")
        assert (await other.post(f"{Q}/{quote['id']}/revise")).status_code == 404
        customer = await world.login("cust_a")
        assert (await customer.post(f"{Q}/{quote['id']}/revise")).status_code == 403


class TestListing:
    async def test_filters_search_and_paging(
        self, world: World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sales = await world.login("sales")
        draft = await create_quote(sales, world)
        _, sent = await sent_quote(world)
        _, for_bob = await sent_quote(world, customer="cust_b")
        revision = (await sales.post(f"{Q}/{sent['id']}/revise")).json()
        await sales.post(f"{Q}/{revision['id']}/send")

        def ids(response: Any) -> set[str]:
            return {item["id"] for item in response.json()["items"]}

        active = await sales.get(Q)
        assert ids(active) == {draft["id"], revision["id"], for_bob["id"]}  # superseded hidden
        assert active.json()["total"] == 3
        assert sent["id"] in ids(await sales.get(Q, params={"status": "all"}))
        assert ids(await sales.get(Q, params={"status": "draft"})) == {draft["id"]}
        assert ids(await sales.get(Q, params={"status": "superseded"})) == {sent["id"]}
        assert ids(await sales.get(Q, params={"q": "Bob"})) == {for_bob["id"]}
        assert ids(await sales.get(Q, params={"q": for_bob["quotation_number"]})) == {for_bob["id"]}
        assert ids(await sales.get(Q, params={"customer_id": str(world.customers["cust_b"])})) == {
            for_bob["id"]
        }

        page = (await sales.get(Q, params={"page_size": 2, "page": 2})).json()
        assert (page["total"], len(page["items"]), page["page"]) == (3, 1, 2)

        row = next(i for i in active.json()["items"] if i["id"] == for_bob["id"])
        assert row["customer_name"] == "Bob Customer"
        assert row["created_by_name"] == "Sam Sales"

        move_clock(monkeypatch, 60)
        assert ids(await sales.get(Q, params={"status": "expired"})) == {
            revision["id"],
            for_bob["id"],
        }
        assert ids(await sales.get(Q, params={"status": "sent"})) == set()

    async def test_listing_is_scoped(self, world: World) -> None:
        sales = await world.login("sales")
        await create_quote(sales, world)
        _, for_alice = await sent_quote(world)
        other = await world.login("sales2")
        assert (await other.get(Q)).json()["total"] == 0
        alice = await world.login("cust_a")
        assert [i["id"] for i in (await alice.get(Q)).json()["items"]] == [for_alice["id"]]
        tech = await world.login("tech")
        assert (await tech.get(Q)).status_code == 403

    async def test_invalid_list_parameters(self, world: World) -> None:
        sales = await world.login("sales")
        for params in ({"status": "bogus"}, {"sort": "price; drop"}, {"page_size": 500}):
            assert (await sales.get(Q, params=params)).status_code == 422


class TestDetailAndActions:
    async def test_actions_follow_role_ownership_and_state(self, world: World) -> None:
        sales = await world.login("sales")
        draft = await create_quote(sales, world)
        assert draft["actions"] == ["edit", "send"]
        assert draft["customer"]["full_name"] == "Alice Customer"
        assert draft["created_by_name"] == "Sam Sales"

        sent = (await sales.post(f"{Q}/{draft['id']}/send")).json()
        # The salesperson may record the customer's decision on their behalf.
        assert sent["actions"] == ["revise", "accept", "reject"]
        alice = await world.login("cust_a")
        assert (await alice.get(f"{Q}/{draft['id']}")).json()["actions"] == ["accept", "reject"]

        order = (await alice.post(f"{Q}/{draft['id']}/accept")).json()
        converted = (await sales.get(f"{Q}/{draft['id']}")).json()
        assert converted["actions"] == []
        assert (converted["order_id"], converted["order_number"]) == (
            order["id"],
            order["order_number"],
        )

    async def test_customers_only_see_revisions_sent_to_them(self, world: World) -> None:
        sales, first = await sent_quote(world)
        await sales.post(f"{Q}/{first['id']}/revise")
        alice = await world.login("cust_a")
        seen = (await alice.get(f"{Q}/{first['id']}")).json()["revisions"]
        assert [r["revision"] for r in seen] == [1]


class TestCustomerCommunication:
    async def test_sending_notifies_the_customer_and_queues_an_email(self, world: World) -> None:
        _, quote = await sent_quote(world)
        alice = await world.login("cust_a")
        notes = await unread(alice, "quotation_sent")
        assert len(notes) == 1
        assert notes[0]["link"] == f"/app/quotations/{quote['id']}"
        async with world.app.state.db.session_factory() as session:
            emails = (
                (
                    await session.execute(
                        select(OutboxMessage).where(OutboxMessage.template == "quotation_sent")
                    )
                )
                .scalars()
                .all()
            )
        assert [(m.recipient, m.payload["quotation_number"]) for m in emails] == [
            ("alice@test.example", quote["quotation_number"])
        ]
        assert emails[0].payload["grand_total"] == quote["grand_total"]

    async def test_customer_decisions_notify_the_salesperson(self, world: World) -> None:
        sales, quote = await sent_quote(world)
        alice = await world.login("cust_a")
        rejected = await alice.post(f"{Q}/{quote['id']}/reject", json={"reason": "Over budget"})
        assert rejected.status_code == 200
        decided = await unread(sales, "quotation_decided")
        assert [n["body"] for n in decided] == ["Over budget"]

    async def test_salesperson_recording_a_decision_is_not_notified(self, world: World) -> None:
        sales, quote = await sent_quote(world)
        assert (await sales.post(f"{Q}/{quote['id']}/accept")).status_code == 201
        assert await unread(sales, "quotation_decided") == []
