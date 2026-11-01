"""The database itself rejects invalid data, even if application code has a bug.

Each case asserts on the constraint/trigger name or message, so a test cannot pass
because some *other* rule happened to fail.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import delete, text, update
from sqlalchemy.exc import DBAPIError

from app.audit.models import AuditLog
from app.inventory.models import StockLevel
from tests.fixtures import World
from tests.integration.test_sales import sent_quote

pytestmark = pytest.mark.db


async def expect_db_error(world: World, statement: Any, fragment: str) -> None:
    async with world.app.state.db.session_factory() as session:
        with pytest.raises(DBAPIError) as caught:
            async with session.begin():
                await session.execute(statement)
    assert fragment in str(caught.value.orig), str(caught.value.orig)


async def test_stock_cannot_go_negative_or_over_reserve(world: World) -> None:
    await expect_db_error(world, update(StockLevel).values(on_hand=-1), "ck_stock_levels")
    await expect_db_error(world, update(StockLevel).values(reserved=999), "ck_stock_levels")


async def test_audit_log_is_append_only(world: World) -> None:
    async with world.app.state.db.session_factory() as session, session.begin():
        session.add(
            AuditLog(
                organization_id=world.org_id, actor_type="system", action="test", entity_type="test"
            )
        )
    await expect_db_error(world, delete(AuditLog), "append-only")
    await expect_db_error(world, update(AuditLog).values(action="tampered"), "append-only")


async def test_sent_quotation_is_frozen(world: World) -> None:
    await sent_quote(world)
    await expect_db_error(
        world,
        text("UPDATE quotations SET subtotal = subtotal + 1, grand_total = grand_total + 1"),
        "no longer a draft",
    )
    await expect_db_error(
        world, text("UPDATE quotation_items SET unit_price = unit_price + 1"), "frozen"
    )
    await expect_db_error(world, text("DELETE FROM quotations"), "only draft quotations")


async def test_one_order_per_quotation(world: World) -> None:
    sales, quote = await sent_quote(world)
    assert (await sales.post(f"/api/v1/quotations/{quote['id']}/accept")).status_code == 201
    duplicate = text(
        "INSERT INTO orders (id, organization_id, order_number, quotation_id, customer_id,"
        " subtotal, discount_total, tax_total, grand_total)"
        " SELECT gen_random_uuid(), organization_id, 'SO-DUPLICATE', quotation_id, customer_id,"
        " subtotal, discount_total, tax_total, grand_total FROM orders"
    )
    await expect_db_error(world, duplicate, "uq_orders_quotation_id")


async def test_overpayment_blocked_by_database(world: World) -> None:
    sales, quote = await sent_quote(world)
    await sales.post(f"/api/v1/quotations/{quote['id']}/accept")
    await expect_db_error(
        world, text("UPDATE orders SET amount_paid = grand_total + 1"), "ck_orders"
    )
