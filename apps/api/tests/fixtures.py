"""World fixture: an organisation, users for every role, two portal customers, a small
catalogue with stock, and helpers to obtain a signed-in HTTP client per user."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.catalog.models import Category, Product, ProductPrice
from app.core.config import Settings
from app.crm.models import Customer
from app.identity import bootstrap
from app.identity.passwords import PasswordService
from app.identity.permissions import RoleName
from app.inventory.models import StockLevel, StockLocation
from app.main import create_app

PASSWORD = "Correct-Horse-Battery-9"  # test-only credential  # gitleaks:allow

KEEP_TABLES = {"alembic_version", "permissions"}

#: key, sku, price, tax %, opening stock (None = not stocked), warranty months,
#: maintenance (every N months, task)
CATALOGUE: list[tuple[str, str, str, str, int | None, int, tuple[int, str] | None]] = [
    ("kit", "SOL-KIT-3KW", "185000.00", "12.00", 5, 60, (6, "Panel cleaning")),
    ("panel", "SOL-PNL-540", "14500.00", "12.00", 1, 0, None),
    ("service", "SVC-INSTALL", "5000.00", "18.00", None, 0, None),
]


@dataclass
class World:
    app: FastAPI
    settings: Settings
    org_id: uuid.UUID
    users: dict[str, uuid.UUID] = field(default_factory=dict)
    emails: dict[str, str] = field(default_factory=dict)
    customers: dict[str, uuid.UUID] = field(default_factory=dict)
    products: dict[str, uuid.UUID] = field(default_factory=dict)
    location_id: uuid.UUID | None = None
    clients: list[AsyncClient] = field(default_factory=list)

    def anonymous(self) -> AsyncClient:
        client = AsyncClient(
            transport=ASGITransport(app=self.app, raise_app_exceptions=False),
            base_url="http://testserver",
            headers={"X-Requested-With": "fetch"},
        )
        self.clients.append(client)
        return client

    async def login(self, who: str, password: str = PASSWORD) -> AsyncClient:
        client = self.anonymous()
        response = await client.post(
            "/api/v1/auth/login", json={"email": self.emails[who], "password": password}
        )
        assert response.status_code == 200, response.text
        return client


async def _truncate(app: FastAPI) -> None:
    async with app.state.db.engine.begin() as conn:
        tables = (
            await conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
        ).scalars()
        names = [f'"{t}"' for t in tables if t not in KEEP_TABLES]
        if names:
            await conn.execute(text(f"TRUNCATE {', '.join(names)} RESTART IDENTITY CASCADE"))


async def build_world(settings: Settings) -> World:
    app = create_app(settings)
    await _truncate(app)
    passwords: PasswordService = app.state.passwords
    async with app.state.db.session_factory() as session, session.begin():
        org = await bootstrap.ensure_organization(
            session, settings.default_organization_slug, "Test Org"
        )
        world = World(app=app, settings=settings, org_id=org.id)
        staff = {
            "admin": ("admin@test.example", "Ada Admin", RoleName.ADMIN),
            "sales": ("sales@test.example", "Sam Sales", RoleName.SALES_EXECUTIVE),
            "sales2": ("sales2@test.example", "Sita Sales", RoleName.SALES_EXECUTIVE),
            "tech": ("tech@test.example", "Tara Tech", RoleName.TECHNICIAN),
            "tech2": ("tech2@test.example", "Tom Tech", RoleName.TECHNICIAN),
        }
        for key, (email, name, role) in staff.items():
            user = await bootstrap.create_user(
                session,
                passwords,
                organization_id=org.id,
                email=email,
                full_name=name,
                password=PASSWORD,
                role=role,
            )
            world.users[key], world.emails[key] = user.id, email
        for key, (email, name, phone) in {
            "cust_a": ("alice@test.example", "Alice Customer", "+919845000001"),
            "cust_b": ("bob@test.example", "Bob Customer", "+919845000002"),
        }.items():
            user = await bootstrap.create_user(
                session,
                passwords,
                organization_id=org.id,
                email=email,
                full_name=name,
                password=PASSWORD,
                role=RoleName.CUSTOMER,
            )
            customer = Customer(
                organization_id=org.id, user_id=user.id, full_name=name, email=email, phone=phone
            )
            session.add(customer)
            await session.flush()
            world.users[key], world.emails[key], world.customers[key] = user.id, email, customer.id

        category = Category(organization_id=org.id, name="Solar", slug="solar")
        session.add(category)
        location = StockLocation(organization_id=org.id, name="Main")
        session.add(location)
        await session.flush()
        world.location_id = location.id
        for key, sku, price, tax, stock, warranty, maintenance in CATALOGUE:
            product = Product(
                organization_id=org.id,
                category_id=category.id,
                sku=sku,
                name=sku.title(),
                slug=sku.lower(),
                current_price=Decimal(price),
                tax_rate=Decimal(tax),
                is_published=True,
                is_stocked=stock is not None,
                warranty_months=warranty,
                maintenance_interval_months=maintenance[0] if maintenance else None,
                maintenance_task=maintenance[1] if maintenance else None,
            )
            session.add(product)
            await session.flush()
            session.add(
                ProductPrice(
                    product_id=product.id, price=product.current_price, tax_rate=product.tax_rate
                )
            )
            if stock is not None:
                session.add(
                    StockLevel(
                        organization_id=org.id,
                        product_id=product.id,
                        location_id=location.id,
                        on_hand=stock,
                    )
                )
            world.products[key] = product.id
    return world


@pytest.fixture
async def world(migrated_database: str) -> AsyncIterator[World]:
    from tests.conftest import make_settings

    w = await build_world(make_settings(database_url=migrated_database))
    yield w
    for client in w.clients:
        await client.aclose()
    await w.app.state.db.dispose()


@pytest.fixture
def make_world(migrated_database: str) -> Callable[..., Awaitable[World]]:
    """Build a world with custom settings (e.g. strict rate limits). Caller disposes."""
    from tests.conftest import make_settings

    async def factory(**overrides: object) -> World:
        return await build_world(make_settings(database_url=migrated_database, **overrides))

    return factory
