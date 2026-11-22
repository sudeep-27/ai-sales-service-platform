"""Server-side authorisation: unauthenticated calls, role limits, privilege escalation."""

from __future__ import annotations

import uuid

import pytest
from fastapi.routing import APIRoute

from app.api.v1.router import PUBLIC_ROUTES
from app.identity.dependencies import get_principal
from app.main import create_app
from tests.conftest import make_settings
from tests.fixtures import World

pytestmark = pytest.mark.db

SOME_ID = str(uuid.uuid4())


def test_every_non_public_route_requires_authentication() -> None:
    """Fails if someone adds an endpoint without an auth/permission dependency."""

    def depends_on_principal(dependant) -> bool:  # type: ignore[no-untyped-def]
        return any(
            d.call is get_principal or depends_on_principal(d) for d in dependant.dependencies
        )

    app = create_app(make_settings())
    unprotected = [
        (method, route.path)
        for route in app.routes
        if isinstance(route, APIRoute) and route.path.startswith("/api/v1")
        for method in route.methods or set()
        if (method, route.path) not in PUBLIC_ROUTES and not depends_on_principal(route.dependant)
    ]
    assert unprotected == [], f"Routes missing an auth dependency: {unprotected}"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/v1/auth/me"),
        ("GET", "/api/v1/users"),
        ("GET", "/api/v1/customers"),
        ("GET", f"/api/v1/customers/{SOME_ID}"),
        ("GET", "/api/v1/quotations"),
        ("POST", f"/api/v1/quotations/{SOME_ID}/accept"),
        ("GET", "/api/v1/orders"),
        ("POST", f"/api/v1/orders/{SOME_ID}/payments"),
        ("GET", "/api/v1/inventory/levels"),
        ("POST", "/api/v1/inventory/receipts"),
        ("POST", "/api/v1/catalog/products"),
        ("PATCH", f"/api/v1/catalog/products/{SOME_ID}"),
        ("GET", f"/api/v1/catalog/products/{SOME_ID}/price-history"),
        ("GET", "/api/v1/inventory/stock"),
        ("GET", "/api/v1/inventory/movements"),
        ("GET", "/api/v1/notifications"),
        ("GET", "/api/v1/appointments"),
        ("POST", "/api/v1/appointments"),
        ("GET", "/api/v1/technicians"),
        ("GET", "/api/v1/assets"),
        ("POST", f"/api/v1/orders/{SOME_ID}/close"),
        ("GET", "/api/v1/tickets"),
        ("POST", "/api/v1/tickets"),
        ("POST", f"/api/v1/tickets/{SOME_ID}/assign"),
        ("GET", "/api/v1/maintenance"),
        ("GET", "/api/v1/recommendations/questionnaires"),
        ("POST", "/api/v1/recommendations/solar/runs"),
        ("GET", "/api/v1/recommendations/runs"),
        ("POST", f"/api/v1/recommendations/runs/{SOME_ID}/request-quote"),
        ("POST", f"/api/v1/tickets/{SOME_ID}/triage/rerun"),
        ("POST", f"/api/v1/tickets/{SOME_ID}/triage/apply"),
        ("GET", "/api/v1/reports/overview"),
        ("GET", "/api/v1/recommendations/settings"),
        ("PUT", "/api/v1/recommendations/settings"),
        ("GET", "/api/v1/assistant/status"),
        ("GET", "/api/v1/assistant/conversations"),
        ("POST", "/api/v1/assistant/conversations"),
        ("POST", f"/api/v1/assistant/conversations/{SOME_ID}/messages"),
        ("DELETE", f"/api/v1/assistant/conversations/{SOME_ID}"),
        ("POST", f"/api/v1/assistant/actions/{SOME_ID}/confirm"),
        ("GET", "/api/v1/knowledge/documents"),
        ("POST", f"/api/v1/knowledge/documents/{SOME_ID}/status"),
        ("GET", "/api/v1/knowledge/search?q=warranty"),
        ("GET", f"/api/v1/tickets/{SOME_ID}/guidance"),
        ("GET", f"/api/v1/tickets/{SOME_ID}/brief"),
        ("POST", "/api/v1/feedback"),
        ("GET", "/api/v1/feedback/pending"),
        ("GET", f"/api/v1/feedback/ticket/{SOME_ID}"),
    ],
)
async def test_unauthenticated_calls_are_rejected(world: World, method: str, path: str) -> None:
    response = await world.anonymous().request(method, path, json={})
    assert response.status_code == 401
    assert response.json()["code"] == "NOT_AUTHENTICATED"


@pytest.mark.parametrize(
    ("who", "method", "path", "body"),
    [
        # technicians: no customer, quotation, order, payment or admin access
        ("tech", "GET", "/api/v1/customers", None),
        ("tech", "GET", "/api/v1/quotations", None),
        ("tech", "GET", "/api/v1/orders", None),
        ("tech", "GET", "/api/v1/users", None),
        ("tech", "GET", "/api/v1/assets", None),
        ("tech", "GET", "/api/v1/technicians", None),
        ("tech", "POST", "/api/v1/appointments", {}),
        ("tech", "POST", "/api/v1/tickets", {}),
        ("tech", "POST", f"/api/v1/tickets/{SOME_ID}/assign", {}),
        ("tech", "GET", "/api/v1/maintenance", None),
        ("tech", "GET", "/api/v1/recommendations/questionnaires", None),
        ("tech", "POST", "/api/v1/recommendations/solar/runs", {"inputs": {}}),
        ("tech", "POST", f"/api/v1/tickets/{SOME_ID}/triage/rerun", None),
        # feedback comes from customers
        ("sales", "GET", "/api/v1/feedback/pending", None),
        ("tech", "GET", "/api/v1/feedback/pending", None),
        # knowledge administration is for admins
        ("tech", "GET", "/api/v1/knowledge/documents", None),
        ("sales", "GET", "/api/v1/knowledge/documents", None),
        ("sales", "POST", f"/api/v1/knowledge/documents/{SOME_ID}/status", {"status": "withdrawn"}),
        # customers: no staff endpoints
        ("cust_a", "GET", "/api/v1/knowledge/documents", None),
        ("cust_a", "GET", "/api/v1/customers", None),
        ("cust_a", "GET", "/api/v1/inventory/levels", None),
        ("cust_a", "POST", "/api/v1/quotations", {"customer_id": SOME_ID, "items": []}),
        ("cust_a", "POST", "/api/v1/appointments", {}),
        ("cust_a", "POST", f"/api/v1/appointments/{SOME_ID}/start", None),
        ("cust_a", "POST", f"/api/v1/orders/{SOME_ID}/close", None),
        ("cust_a", "POST", f"/api/v1/tickets/{SOME_ID}/resolve", {"notes": "done"}),
        ("cust_a", "POST", f"/api/v1/tickets/{SOME_ID}/parts", {}),
        ("cust_a", "PATCH", f"/api/v1/tickets/{SOME_ID}", {}),
        # sales: no administrative powers
        ("sales", "GET", "/api/v1/users", None),
        (
            "sales",
            "POST",
            "/api/v1/users",
            {
                "email": "x@test.example",
                "full_name": "X Y",
                "role": "admin",
                "password": "Brand-New-Secret-77",
            },
        ),
        ("sales", "POST", "/api/v1/inventory/receipts", None),
        ("sales", "POST", "/api/v1/catalog/categories", {"name": "Hack", "slug": "hack"}),
        ("sales", "POST", f"/api/v1/quotations/{SOME_ID}/approve", None),
        ("sales", "POST", f"/api/v1/orders/{SOME_ID}/cancel", {"reason": "because"}),
        ("sales", "POST", f"/api/v1/appointments/{SOME_ID}/complete", {}),
        ("sales", "POST", f"/api/v1/tickets/{SOME_ID}/assign", {}),
        ("sales", "POST", f"/api/v1/tickets/{SOME_ID}/start", None),
        # quote requests come from customers; staff start a quotation instead
        ("sales", "POST", f"/api/v1/recommendations/runs/{SOME_ID}/request-quote", {}),
        # triage decisions are an admin's
        ("sales", "POST", f"/api/v1/tickets/{SOME_ID}/triage/apply", {"version": 1}),
        ("cust_a", "POST", f"/api/v1/tickets/{SOME_ID}/triage/rerun", None),
        # business reports are an admin's
        ("sales", "GET", "/api/v1/reports/overview", None),
        ("tech", "GET", "/api/v1/reports/overview", None),
        ("cust_a", "GET", "/api/v1/reports/overview", None),
        # scoring weights are a catalogue manager's
        ("sales", "PUT", "/api/v1/recommendations/settings", {"exclude_out_of_stock": True}),
        ("tech", "GET", "/api/v1/recommendations/settings", None),
    ],
)
async def test_roles_are_limited(
    world: World, who: str, method: str, path: str, body: object
) -> None:
    client = await world.login(who)
    response = await client.request(method, path, json=body)
    assert response.status_code == 403, response.text


async def test_technician_can_read_stock(world: World) -> None:
    client = await world.login("tech")
    assert (await client.get("/api/v1/inventory/levels")).status_code == 200


async def test_sales_cannot_escalate_via_role_endpoint(world: World) -> None:
    sales = await world.login("sales")
    response = await sales.patch(
        f"/api/v1/users/{world.users['sales']}/role", json={"role": "admin"}
    )
    assert response.status_code == 403
    me = await sales.get("/api/v1/auth/me")
    assert me.json()["role"] == "sales_executive"


async def test_role_change_forces_fresh_sign_in(world: World) -> None:
    admin = await world.login("admin")
    sales = await world.login("sales")
    response = await admin.patch(
        f"/api/v1/users/{world.users['sales']}/role", json={"role": "technician"}
    )
    assert response.status_code == 200
    assert response.json()["role"] == "technician"
    assert (await sales.get("/api/v1/auth/me")).status_code == 401  # old session revoked


async def test_customer_accounts_cannot_become_staff(world: World) -> None:
    admin = await world.login("admin")
    response = await admin.patch(
        f"/api/v1/users/{world.users['cust_a']}/role", json={"role": "admin"}
    )
    assert response.status_code == 422
    assert response.json()["code"] == "ROLE_NOT_ALLOWED"


async def test_last_admin_cannot_be_removed(world: World) -> None:
    admin = await world.login("admin")
    demote = await admin.patch(
        f"/api/v1/users/{world.users['admin']}/role", json={"role": "sales_executive"}
    )
    assert demote.status_code == 422
    assert demote.json()["code"] == "LAST_ADMIN"
    self_off = await admin.post(f"/api/v1/users/{world.users['admin']}/deactivate")
    assert self_off.status_code == 403


async def test_deactivation_revokes_sessions(world: World) -> None:
    admin = await world.login("admin")
    tech = await world.login("tech")
    assert (await admin.post(f"/api/v1/users/{world.users['tech']}/deactivate")).status_code == 200
    assert (await tech.get("/api/v1/inventory/levels")).status_code == 401


class TestCustomerRecords:
    async def test_customer_sees_only_their_own_record(self, world: World) -> None:
        alice = await world.login("cust_a")
        own = await alice.get(f"/api/v1/customers/{world.customers['cust_a']}")
        assert own.status_code == 200
        other = await alice.get(f"/api/v1/customers/{world.customers['cust_b']}")
        assert other.status_code == 404  # not 403: existence is not revealed

    async def test_staff_can_create_and_search_customers(self, world: World) -> None:
        sales = await world.login("sales")
        created = await sales.post(
            "/api/v1/customers", json={"full_name": "Meera K", "phone": "+91 98450 33333"}
        )
        assert created.status_code == 201
        assert created.json()["phone"] == "+919845033333"
        dup = await sales.post(
            "/api/v1/customers", json={"full_name": "Meera Dup", "phone": "9845033333"}
        )
        assert dup.status_code == 409
        found = await sales.get("/api/v1/customers", params={"q": "meera"})
        assert [c["full_name"] for c in found.json()] == ["Meera K"]
        wildcard = await sales.get("/api/v1/customers", params={"q": "%"})
        assert wildcard.json() == []  # LIKE wildcards are matched literally

    async def test_customer_payload_validation(self, world: World) -> None:
        sales = await world.login("sales")
        no_contact = await sales.post("/api/v1/customers", json={"full_name": "No Contact"})
        assert no_contact.status_code == 422
        bad_phone = await sales.post(
            "/api/v1/customers", json={"full_name": "Bad Phone", "phone": "12345"}
        )
        assert bad_phone.status_code == 422
