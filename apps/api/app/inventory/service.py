"""Stock changes. Rules:
- every change locks the stock_levels row (SELECT ... FOR UPDATE), and multiple rows are
  always locked in (product_id, location_id) order to avoid deadlocks;
- every change writes an immutable stock_movements row in the same transaction;
- database CHECK constraints are the last line of defence (on_hand >= reserved >= 0).
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import Subquery, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import service as audit
from app.catalog.models import Category, Product
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.core.ids import uuid7
from app.core.search import like_pattern
from app.engagement.service import NotificationContent, notify_role
from app.identity.models import User
from app.identity.permissions import RoleName
from app.identity.principal import Principal
from app.inventory.models import StockLevel, StockLocation, StockMovement, StockReservation
from app.inventory.schemas import (
    LocationCreate,
    MovementRead,
    StockAdjustment,
    StockLevelRead,
    StockReceipt,
    StockRow,
)


async def create_location(
    session: AsyncSession, principal: Principal, payload: LocationCreate
) -> StockLocation:
    try:
        async with session.begin():
            location = StockLocation(
                organization_id=principal.organization_id, name=payload.name, type=payload.type
            )
            session.add(location)
            await session.flush()
            await session.refresh(location)
    except IntegrityError as exc:
        raise ConflictError(
            "A location with this name already exists.", code="LOCATION_EXISTS"
        ) from exc
    return location


async def _lock_level(
    session: AsyncSession, organization_id: uuid.UUID, product_id: uuid.UUID, location_id: uuid.UUID
) -> StockLevel:
    """Lock (creating if needed) the stock level row for a product at a location."""
    product_ok = (
        await session.execute(
            select(Product.id).where(
                Product.id == product_id, Product.organization_id == organization_id
            )
        )
    ).first()
    location_ok = (
        await session.execute(
            select(StockLocation.id).where(
                StockLocation.id == location_id, StockLocation.organization_id == organization_id
            )
        )
    ).first()
    if product_ok is None or location_ok is None:
        raise NotFoundError("Product or location not found.")
    # Race-safe create: concurrent first receipts both reach ON CONFLICT DO NOTHING.
    await session.execute(
        pg_insert(StockLevel)
        .values(
            id=uuid7(),
            organization_id=organization_id,
            product_id=product_id,
            location_id=location_id,
        )
        .on_conflict_do_nothing(constraint="uq_stock_levels_product_id_location_id")
    )
    return (
        await session.execute(
            select(StockLevel)
            .where(StockLevel.product_id == product_id, StockLevel.location_id == location_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one()


def _movement(
    level: StockLevel,
    movement_type: str,
    quantity: int,
    *,
    actor_id: uuid.UUID | None,
    reference_type: str | None = None,
    reference_id: uuid.UUID | None = None,
    reason: str | None = None,
) -> StockMovement:
    return StockMovement(
        organization_id=level.organization_id,
        product_id=level.product_id,
        location_id=level.location_id,
        movement_type=movement_type,
        quantity=quantity,
        on_hand_after=level.on_hand,
        reserved_after=level.reserved,
        reference_type=reference_type,
        reference_id=reference_id,
        reason=reason,
        created_by=actor_id,
    )


async def receive(session: AsyncSession, principal: Principal, payload: StockReceipt) -> StockLevel:
    async with session.begin():
        level = await _lock_level(
            session, principal.organization_id, payload.product_id, payload.location_id
        )
        level.on_hand += payload.quantity
        session.add(
            _movement(
                level,
                "receipt",
                payload.quantity,
                actor_id=principal.user_id,
                reason=payload.reason,
            )
        )
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="stock.received",
            entity_type="stock_level",
            entity_id=level.id,
            actor=principal,
            after={"quantity": payload.quantity, "on_hand": level.on_hand},
        )
        await session.flush()
    return level


async def adjust(
    session: AsyncSession, principal: Principal, payload: StockAdjustment
) -> StockLevel:
    if payload.quantity == 0:
        raise BusinessRuleError("An adjustment must change the quantity.", code="ZERO_ADJUSTMENT")
    async with session.begin():
        level = await _lock_level(
            session, principal.organization_id, payload.product_id, payload.location_id
        )
        new_on_hand = level.on_hand + payload.quantity
        if new_on_hand < level.reserved:
            raise ConflictError(
                f"Only {level.on_hand - level.reserved} unreserved units can be removed.",
                code="INSUFFICIENT_STOCK",
            )
        before = level.on_hand
        watch = await stock_totals(session, principal.organization_id, [payload.product_id])
        watch.setdefault(payload.product_id, StockTotals(0, 0))
        level.on_hand = new_on_hand
        session.add(
            _movement(
                level,
                "adjustment",
                payload.quantity,
                actor_id=principal.user_id,
                reason=payload.reason,
            )
        )
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="stock.adjusted",
            entity_type="stock_level",
            entity_id=level.id,
            actor=principal,
            before={"on_hand": before},
            after={"on_hand": new_on_hand, "reason": payload.reason},
        )
        await session.flush()
        await _alert_low_stock(session, principal.organization_id, watch)
    return level


async def list_levels(session: AsyncSession, organization_id: uuid.UUID) -> list[StockLevel]:
    async with session.begin():
        return list(
            (
                await session.execute(
                    select(StockLevel)
                    .where(StockLevel.organization_id == organization_id)
                    .order_by(StockLevel.product_id, StockLevel.location_id)
                )
            ).scalars()
        )


# ------------------------------------------------------------------ used by the sales service


@dataclass(frozen=True, slots=True)
class ReservationLine:
    order_item_id: uuid.UUID
    product_id: uuid.UUID
    quantity: Decimal


def units(quantity: Decimal) -> int:
    """Stock is counted in whole units; fractional order quantities round up."""
    return max(1, math.ceil(quantity))


async def reserve_all_or_nothing(
    session: AsyncSession,
    organization_id: uuid.UUID,
    lines: list[ReservationLine],
    actor_id: uuid.UUID | None,
) -> bool:
    """Reserve stock for every line from a single location each, or reserve nothing.

    Must be called inside the caller's transaction. Returns False when any line cannot be
    fully reserved (the order then waits for stock).
    """
    if not lines:
        return True
    needed: dict[uuid.UUID, int] = {}
    for line in lines:
        needed[line.product_id] = needed.get(line.product_id, 0) + units(line.quantity)

    levels = (
        (
            await session.execute(
                select(StockLevel)
                .where(
                    StockLevel.organization_id == organization_id, StockLevel.product_id.in_(needed)
                )
                .order_by(StockLevel.product_id, StockLevel.location_id)  # deterministic lock order
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )

    watch = {product_id: StockTotals(0, 0) for product_id in needed} | await stock_totals(
        session, organization_id, needed
    )
    chosen: dict[uuid.UUID, StockLevel] = {}
    for product_id, quantity in needed.items():
        candidates = [
            lv for lv in levels if lv.product_id == product_id and lv.available >= quantity
        ]
        if not candidates:
            return False
        chosen[product_id] = max(candidates, key=lambda lv: lv.available)

    for line in lines:
        level = chosen[line.product_id]
        qty = units(line.quantity)
        level.reserved += qty
        session.add(
            StockReservation(
                organization_id=organization_id,
                order_item_id=line.order_item_id,
                product_id=line.product_id,
                location_id=level.location_id,
                quantity=qty,
            )
        )
        session.add(
            _movement(
                level,
                "reservation",
                qty,
                actor_id=actor_id,
                reference_type="order_item",
                reference_id=line.order_item_id,
            )
        )
    await session.flush()
    await _alert_low_stock(session, organization_id, watch)
    return True


async def release_for_order_items(
    session: AsyncSession,
    organization_id: uuid.UUID,
    order_item_ids: list[uuid.UUID],
    actor_id: uuid.UUID | None,
) -> int:
    """Release active reservations for the given order items. Returns units released."""
    if not order_item_ids:
        return 0
    reservations = (
        (
            await session.execute(
                select(StockReservation)
                .where(
                    StockReservation.order_item_id.in_(order_item_ids),
                    StockReservation.status == "active",
                )
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    if not reservations:
        return 0
    keys = sorted({(r.product_id, r.location_id) for r in reservations})
    levels: dict[tuple[uuid.UUID, uuid.UUID], StockLevel] = {}
    for product_id, location_id in keys:  # same lock order as reservation
        levels[(product_id, location_id)] = (
            await session.execute(
                select(StockLevel)
                .where(StockLevel.product_id == product_id, StockLevel.location_id == location_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
    released = 0
    for reservation in reservations:
        level = levels[(reservation.product_id, reservation.location_id)]
        level.reserved -= reservation.quantity
        reservation.status = "released"
        released += reservation.quantity
        session.add(
            _movement(
                level,
                "release",
                -reservation.quantity,
                actor_id=actor_id,
                reference_type="order_item",
                reference_id=reservation.order_item_id,
            )
        )
    await session.flush()
    return released


async def issue_for_order_items(
    session: AsyncSession,
    organization_id: uuid.UUID,
    order_item_ids: list[uuid.UUID],
    actor_id: uuid.UUID | None,
) -> dict[uuid.UUID, int]:
    """Hand reserved stock over to the customer (installation completed): each active
    reservation becomes 'issued' and leaves both on-hand and reserved. Availability does not
    change, so no low-stock alert is due. Returns units issued per order item."""
    if not order_item_ids:
        return {}
    reservations = (
        (
            await session.execute(
                select(StockReservation)
                .where(
                    StockReservation.organization_id == organization_id,
                    StockReservation.order_item_id.in_(order_item_ids),
                    StockReservation.status == "active",
                )
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    keys = sorted({(r.product_id, r.location_id) for r in reservations})
    levels: dict[tuple[uuid.UUID, uuid.UUID], StockLevel] = {}
    for product_id, location_id in keys:  # same lock order as reservation
        levels[(product_id, location_id)] = (
            await session.execute(
                select(StockLevel)
                .where(StockLevel.product_id == product_id, StockLevel.location_id == location_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
    issued: dict[uuid.UUID, int] = {}
    for reservation in reservations:
        level = levels[(reservation.product_id, reservation.location_id)]
        level.reserved -= reservation.quantity
        level.on_hand -= reservation.quantity
        reservation.status = "issued"
        issued[reservation.order_item_id] = (
            issued.get(reservation.order_item_id, 0) + reservation.quantity
        )
        session.add(
            _movement(
                level,
                "issue",
                -reservation.quantity,
                actor_id=actor_id,
                reference_type="order_item",
                reference_id=reservation.order_item_id,
            )
        )
    await session.flush()
    return issued


async def issue_for_ticket(
    session: AsyncSession,
    organization_id: uuid.UUID,
    product_id: uuid.UUID,
    units: int,
    *,
    ticket_id: uuid.UUID,
    actor_id: uuid.UUID | None,
) -> StockMovement:
    """Take free (unreserved) stock for a service job from the location with the most
    available, in the caller's transaction. Raises STOCK_UNAVAILABLE when no single location
    has enough; may raise a low-stock alert."""
    watch = {product_id: StockTotals(0, 0)} | await stock_totals(
        session, organization_id, [product_id]
    )
    levels = (
        (
            await session.execute(
                select(StockLevel)
                .where(
                    StockLevel.organization_id == organization_id,
                    StockLevel.product_id == product_id,
                )
                .order_by(StockLevel.location_id)  # same lock order as everywhere else
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )
    candidates = [lv for lv in levels if lv.available >= units]
    if not candidates:
        raise ConflictError(
            "Not enough free stock of this part. Receive stock first.", code="STOCK_UNAVAILABLE"
        )
    level = max(candidates, key=lambda lv: lv.available)
    level.on_hand -= units
    movement = _movement(
        level,
        "issue",
        -units,
        actor_id=actor_id,
        reference_type="ticket",
        reference_id=ticket_id,
        reason="Used on a service ticket",
    )
    session.add(movement)
    await session.flush()
    await _alert_low_stock(session, organization_id, watch)
    return movement


# ------------------------------------------------------------------ stock views & alerts


@dataclass(frozen=True, slots=True)
class StockTotals:
    on_hand: int
    reserved: int

    @property
    def available(self) -> int:
        return self.on_hand - self.reserved


async def reserved_units(
    session: AsyncSession, order_item_ids: list[uuid.UUID]
) -> dict[uuid.UUID, int]:
    """Units currently reserved (active reservations) per order item, for order pages."""
    if not order_item_ids:
        return {}
    rows = (
        await session.execute(
            select(StockReservation.order_item_id, func.sum(StockReservation.quantity))
            .where(
                StockReservation.order_item_id.in_(order_item_ids),
                StockReservation.status == "active",
            )
            .group_by(StockReservation.order_item_id)
        )
    ).all()
    return {item_id: int(total) for item_id, total in rows}


def is_low(available: int, threshold: int) -> bool:
    """A product is low on stock when a threshold is set and availability has reached it."""
    return threshold > 0 and available <= threshold


def totals_subquery(organization_id: uuid.UUID) -> Subquery:
    """Per-product stock summed over locations (for joins from other queries)."""
    return (
        select(
            StockLevel.product_id.label("product_id"),
            func.sum(StockLevel.on_hand).label("on_hand"),
            func.sum(StockLevel.reserved).label("reserved"),
            func.sum(StockLevel.on_hand - StockLevel.reserved).label("available"),
        )
        .where(StockLevel.organization_id == organization_id)
        .group_by(StockLevel.product_id)
        .subquery("stock_totals")
    )


async def stock_totals(
    session: AsyncSession, organization_id: uuid.UUID, product_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, StockTotals]:
    ids = list(set(product_ids))
    if not ids:
        return {}
    rows = await session.execute(
        select(StockLevel.product_id, func.sum(StockLevel.on_hand), func.sum(StockLevel.reserved))
        .where(StockLevel.organization_id == organization_id, StockLevel.product_id.in_(ids))
        .group_by(StockLevel.product_id)
    )
    return {pid: StockTotals(int(on_hand), int(reserved)) for pid, on_hand, reserved in rows}


async def _alert_low_stock(
    session: AsyncSession,
    organization_id: uuid.UUID,
    before: dict[uuid.UUID, StockTotals],
) -> None:
    """Notify admins about products that have just crossed their low-stock threshold.

    Called in the same transaction as the stock change, after it is flushed, so the alert
    exists only if the change commits. Only the crossing triggers a notification, not every
    later change while the product stays low.
    """
    after = await stock_totals(session, organization_id, before)
    products = (
        await session.execute(
            select(Product.id, Product.sku, Product.name, Product.low_stock_threshold).where(
                Product.id.in_(list(before)), Product.low_stock_threshold > 0
            )
        )
    ).all()
    for product_id, sku, name, threshold in products:
        old = before.get(product_id, StockTotals(0, 0)).available
        new = after.get(product_id, StockTotals(0, 0)).available
        if not is_low(old, threshold) and is_low(new, threshold):
            await notify_role(
                session,
                organization_id,
                RoleName.ADMIN,
                NotificationContent(
                    kind="low_stock",
                    title=f"Low stock: {name}",
                    body=f"{sku} has {new} available (alert level {threshold}).",
                    link=f"/app/inventory?product={product_id}",
                    entity_type="product",
                    entity_id=product_id,
                ),
            )


async def _list_stock(
    session: AsyncSession,
    organization_id: uuid.UUID,
    *,
    q: str | None,
    category_id: uuid.UUID | None,
    status: str,
    sort: str,
    page: int,
    page_size: int,
) -> tuple[list[StockRow], int]:
    totals = totals_subquery(organization_id)
    available = func.coalesce(totals.c.available, 0)
    query = (
        select(
            Product.id,
            Product.sku,
            Product.name,
            Category.name,
            func.coalesce(totals.c.on_hand, 0),
            func.coalesce(totals.c.reserved, 0),
            available,
            Product.low_stock_threshold,
        )
        .join(Category, Category.id == Product.category_id)
        .outerjoin(totals, totals.c.product_id == Product.id)
        .where(
            Product.organization_id == organization_id,
            Product.is_stocked.is_(True),
            Product.archived_at.is_(None),
        )
    )
    pattern = like_pattern(q or "")
    if pattern:
        query = query.where(
            or_(Product.name.ilike(pattern, escape="\\"), Product.sku.ilike(pattern, escape="\\"))
        )
    if category_id:
        query = query.where(Product.category_id == category_id)
    if status == "low":
        query = query.where(
            Product.low_stock_threshold > 0, available <= Product.low_stock_threshold
        )
    elif status == "out":
        query = query.where(available <= 0)

    total = (await session.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    order = {
        "name": [Product.name.asc()],
        "-name": [Product.name.desc()],
        "sku": [Product.sku.asc()],
        "available": [available.asc(), Product.name.asc()],
        "-available": [available.desc(), Product.name.asc()],
    }[sort]
    rows = (
        await session.execute(
            query.order_by(*order, Product.id).offset((page - 1) * page_size).limit(page_size)
        )
    ).all()

    product_ids = [row[0] for row in rows]
    levels: dict[uuid.UUID, list[StockLevelRead]] = {pid: [] for pid in product_ids}
    if product_ids:
        for level in (
            await session.execute(
                select(StockLevel)
                .where(StockLevel.product_id.in_(product_ids))
                .order_by(StockLevel.location_id)
            )
        ).scalars():
            levels[level.product_id].append(
                StockLevelRead(
                    product_id=level.product_id,
                    location_id=level.location_id,
                    on_hand=level.on_hand,
                    reserved=level.reserved,
                    available=level.available,
                )
            )
    result = [
        StockRow(
            product_id=pid,
            sku=sku,
            name=name,
            category_name=category_name,
            on_hand=int(on_hand),
            reserved=int(reserved),
            available=int(avail),
            low_stock_threshold=threshold,
            is_low=is_low(int(avail), threshold),
            is_out=int(avail) <= 0,
            locations=levels[pid],
        )
        for pid, sku, name, category_name, on_hand, reserved, avail, threshold in rows
    ]
    return result, int(total)


async def _list_movements(
    session: AsyncSession,
    organization_id: uuid.UUID,
    *,
    product_id: uuid.UUID | None,
    movement_type: str | None,
    page: int,
    page_size: int,
) -> tuple[list[MovementRead], int]:
    query = (
        select(StockMovement, Product.sku, Product.name, StockLocation.name, User.full_name)
        .join(Product, Product.id == StockMovement.product_id)
        .join(StockLocation, StockLocation.id == StockMovement.location_id)
        .outerjoin(User, User.id == StockMovement.created_by)
        .where(StockMovement.organization_id == organization_id)
    )
    if product_id:
        query = query.where(StockMovement.product_id == product_id)
    if movement_type:
        query = query.where(StockMovement.movement_type == movement_type)
    total = (await session.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    rows = (
        await session.execute(
            query.order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    items = [
        MovementRead(
            id=m.id,
            product_id=m.product_id,
            sku=sku,
            product_name=product_name,
            location_id=m.location_id,
            location_name=location_name,
            movement_type=m.movement_type,
            quantity=m.quantity,
            on_hand_after=m.on_hand_after,
            reserved_after=m.reserved_after,
            reference_type=m.reference_type,
            reference_id=m.reference_id,
            reason=m.reason,
            created_by_name=actor,
            created_at=m.created_at,
        )
        for m, sku, product_name, location_name, actor in rows
    ]
    return items, int(total)


async def _list_locations(session: AsyncSession, organization_id: uuid.UUID) -> list[StockLocation]:
    return list(
        (
            await session.execute(
                select(StockLocation)
                .where(StockLocation.organization_id == organization_id)
                .order_by(StockLocation.name)
            )
        ).scalars()
    )


async def list_stock(
    session: AsyncSession, organization_id: uuid.UUID, **filters: Any
) -> tuple[list[StockRow], int]:
    async with session.begin():
        return await _list_stock(session, organization_id, **filters)


async def list_movements(
    session: AsyncSession, organization_id: uuid.UUID, **filters: Any
) -> tuple[list[MovementRead], int]:
    async with session.begin():
        return await _list_movements(session, organization_id, **filters)


async def list_locations(session: AsyncSession, organization_id: uuid.UUID) -> list[StockLocation]:
    async with session.begin():
        return await _list_locations(session, organization_id)
