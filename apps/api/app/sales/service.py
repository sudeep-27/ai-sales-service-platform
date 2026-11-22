"""Quotation → order → payment use cases. Each public function is a single transaction.

Prices, tax and totals are always calculated here from the catalogue. Clients send
products, quantities and discount percentages only (CLAUDE.md rule 5).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, selectinload

from app.audit import service as audit
from app.catalog.models import Product
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError, PermissionDeniedError
from app.core.search import like_pattern
from app.core.timeutil import today_ist, utcnow
from app.crm import lead_service
from app.crm.models import Customer, Lead
from app.engagement import service as engagement
from app.engagement.service import NotificationContent
from app.identity.models import User
from app.identity.permissions import RoleName
from app.identity.principal import Principal
from app.inventory import service as inventory
from app.recommendations import service as recommendations
from app.sales import policies
from app.sales.models import Order, OrderItem, Payment, Quotation, QuotationItem
from app.sales.pricing import LineAmounts, Totals, price_line, total
from app.sales.schemas import (
    OrderBase,
    OrderDetail,
    OrderItemDetail,
    OrderItemRead,
    OrderListItem,
    PaymentCreate,
    PaymentDetail,
    PaymentRead,
    PreviewLine,
    QuotationCreate,
    QuotationCustomer,
    QuotationDetail,
    QuotationLineIn,
    QuotationListItem,
    QuotationPreview,
    QuotationRead,
    QuotationUpdate,
    RevisionSummary,
)
from app.sales.states import (
    OPEN_ORDER_STATUSES,
    PREPARING_STATUSES,
    OrderStatus,
    QuotationStatus,
    ensure_order_transition,
    ensure_quotation_transition,
    is_expired,
    payment_status,
)
from app.tenancy.models import Organization
from app.tenancy.numbering import next_document_number

DEFAULT_DISCOUNT_LIMIT = Decimal("10.00")
DEFAULT_VALIDITY_DAYS = 30
CONVERTED_STATUSES = frozenset({QuotationStatus.ACCEPTED.value, QuotationStatus.CONVERTED.value})


# ------------------------------------------------------------------ pricing


@dataclass(frozen=True, slots=True)
class PricedLine:
    product: Product
    quantity: Decimal
    discount_percent: Decimal
    amounts: LineAmounts


@dataclass(frozen=True, slots=True)
class PricedQuote:
    lines: list[PricedLine]
    totals: Totals
    discount_limit: Decimal

    @property
    def requires_approval(self) -> bool:
        return any(line.discount_percent > self.discount_limit for line in self.lines)


def _discount_limit(org: Organization) -> Decimal:
    return Decimal(str(org.settings.get("discount_approval_limit_percent", DEFAULT_DISCOUNT_LIMIT)))


def _default_valid_until(org: Organization, today: date) -> date:
    return today + timedelta(
        days=int(org.settings.get("quote_validity_days", DEFAULT_VALIDITY_DAYS))
    )


async def _organization(session: AsyncSession, principal: Principal) -> Organization:
    return (
        await session.execute(
            select(Organization).where(Organization.id == principal.organization_id)
        )
    ).scalar_one()


async def _price_lines(
    session: AsyncSession, org: Organization, lines: Sequence[QuotationLineIn]
) -> PricedQuote:
    """Price every line from the catalogue's current price and tax rate."""
    product_ids = {line.product_id for line in lines}
    products = {
        p.id: p
        for p in (
            await session.execute(
                select(Product).where(
                    Product.id.in_(product_ids), Product.organization_id == org.id
                )
            )
        ).scalars()
    }
    unavailable = [
        pid for pid in product_ids if pid not in products or products[pid].archived_at is not None
    ]
    if unavailable:
        names = sorted(products[pid].sku for pid in unavailable if pid in products)
        detail = f" ({', '.join(names)})" if names else ""
        raise NotFoundError(
            f"One or more products are unavailable{detail}.", code="PRODUCT_UNAVAILABLE"
        )
    priced = [
        PricedLine(
            product=products[line.product_id],
            quantity=line.quantity,
            discount_percent=line.discount_percent,
            amounts=price_line(
                line.quantity,
                products[line.product_id].current_price,
                line.discount_percent,
                products[line.product_id].tax_rate,
            ),
        )
        for line in lines
    ]
    return PricedQuote(
        lines=priced,
        totals=total([line.amounts for line in priced]),
        discount_limit=_discount_limit(org),
    )


def _apply_lines(quotation: Quotation, priced: PricedQuote) -> None:
    """Snapshot the priced lines onto a draft: later catalogue changes never alter it."""
    for line_no, line in enumerate(priced.lines, start=1):
        quotation.items.append(
            QuotationItem(
                line_no=line_no,
                product_id=line.product.id,
                sku_snapshot=line.product.sku,
                description_snapshot=line.product.name,
                quantity=line.quantity,
                unit_price=line.product.current_price,
                discount_percent=line.discount_percent,
                discount_amount=line.amounts.discount_amount,
                tax_rate=line.product.tax_rate,
                tax_amount=line.amounts.tax_amount,
                line_total=line.amounts.line_total,
            )
        )
    quotation.subtotal = priced.totals.subtotal
    quotation.discount_total = priced.totals.discount_total
    quotation.tax_total = priced.totals.tax_total
    quotation.grand_total = priced.totals.grand_total
    quotation.discount_requires_approval = priced.requires_approval


def _check_validity(valid_until: date, today: date) -> None:
    if valid_until < today:
        raise BusinessRuleError(
            "The validity date cannot be in the past.", code="INVALID_VALID_UNTIL"
        )


async def preview_quotation(
    session: AsyncSession, principal: Principal, lines: Sequence[QuotationLineIn]
) -> QuotationPreview:
    """Server-calculated lines and totals for an unsaved quotation (nothing is written)."""
    async with session.begin():
        org = await _organization(session, principal)
        priced = await _price_lines(session, org, lines)
    return QuotationPreview(
        currency=org.currency,
        items=[
            PreviewLine(
                line_no=line_no,
                product_id=line.product.id,
                sku=line.product.sku,
                description=line.product.name,
                quantity=line.quantity,
                unit_price=line.product.current_price,
                discount_percent=line.discount_percent,
                discount_amount=line.amounts.discount_amount,
                tax_rate=line.product.tax_rate,
                tax_amount=line.amounts.tax_amount,
                line_total=line.amounts.line_total,
                exceeds_discount_limit=line.discount_percent > priced.discount_limit,
            )
            for line_no, line in enumerate(priced.lines, start=1)
        ],
        subtotal=priced.totals.subtotal,
        discount_total=priced.totals.discount_total,
        tax_total=priced.totals.tax_total,
        grand_total=priced.totals.grand_total,
        discount_requires_approval=priced.requires_approval,
        discount_limit_percent=priced.discount_limit,
    )


# ------------------------------------------------------------------ quotations


async def create_quotation(
    session: AsyncSession, principal: Principal, payload: QuotationCreate
) -> QuotationDetail:
    async with session.begin():
        org = await _organization(session, principal)
        customer = (
            await session.execute(
                select(Customer).where(
                    Customer.id == payload.customer_id, Customer.organization_id == org.id
                )
            )
        ).scalar_one_or_none()
        if customer is None or customer.anonymized_at is not None:
            raise NotFoundError("Customer not found.", code="CUSTOMER_NOT_FOUND")
        if payload.lead_id is not None:
            lead = (
                await session.execute(
                    select(Lead).where(Lead.id == payload.lead_id, Lead.organization_id == org.id)
                )
            ).scalar_one_or_none()
            if lead is None or lead.customer_id != customer.id:
                raise NotFoundError("Lead not found for this customer.", code="LEAD_NOT_FOUND")
        if payload.recommendation_run_id is not None:
            run = await recommendations.run_ref(session, principal, payload.recommendation_run_id)
            if run.customer_id != customer.id:
                raise BusinessRuleError(
                    "That recommendation was made for a different customer.",
                    code="RECOMMENDATION_CUSTOMER_MISMATCH",
                )

        today = today_ist()
        valid_until = payload.valid_until or _default_valid_until(org, today)
        _check_validity(valid_until, today)
        priced = await _price_lines(session, org, payload.items)

        quotation = Quotation(
            organization_id=org.id,
            quotation_number=await next_document_number(session, org.id, "quotation"),
            customer_id=customer.id,
            lead_id=payload.lead_id,
            recommendation_run_id=payload.recommendation_run_id,
            valid_until=valid_until,
            currency=org.currency,
            notes=payload.notes,
            created_by=principal.user_id,
        )
        _apply_lines(quotation, priced)
        session.add(quotation)
        await session.flush()
        audit.record(
            session,
            organization_id=org.id,
            action="quotation.created",
            entity_type="quotation",
            entity_id=quotation.id,
            actor=principal,
            after={"number": quotation.quotation_number, "grand_total": quotation.grand_total},
        )
    return await get_quotation(session, principal, quotation.id)


async def update_quotation(
    session: AsyncSession, principal: Principal, quotation_id: uuid.UUID, payload: QuotationUpdate
) -> QuotationDetail:
    """Replace a draft's lines, validity and notes; prices are re-read from the catalogue."""
    async with session.begin():
        quotation = await _load_quotation(session, principal, quotation_id, lock=True)
        if not policies.can_manage_quotation(principal, quotation):
            raise PermissionDeniedError("You can only change your own quotations.")
        if quotation.status != QuotationStatus.DRAFT.value:
            raise ConflictError(
                "Only draft quotations can be changed. Move it back to draft or create a revision.",
                code="QUOTE_NOT_DRAFT",
            )
        if quotation.version != payload.version:
            raise ConflictError(
                "Someone else changed this quotation. Reload it and try again.",
                code="VERSION_CONFLICT",
            )
        org = await _organization(session, principal)
        if payload.valid_until is not None:
            _check_validity(payload.valid_until, today_ist())
            quotation.valid_until = payload.valid_until
        quotation.notes = payload.notes
        priced = await _price_lines(session, org, payload.items)
        before = quotation.grand_total
        quotation.items.clear()
        await session.flush()  # delete the old lines before line numbers are reused
        _apply_lines(quotation, priced)
        quotation.version += 1
        audit.record(
            session,
            organization_id=org.id,
            action="quotation.updated",
            entity_type="quotation",
            entity_id=quotation.id,
            actor=principal,
            before={"grand_total": before},
            after={"grand_total": quotation.grand_total, "lines": len(priced.lines)},
        )
        await session.flush()
    return await get_quotation(session, principal, quotation_id)


async def _load_quotation(
    session: AsyncSession, principal: Principal, quotation_id: uuid.UUID, *, lock: bool = False
) -> Quotation:
    query = policies.scope_quotations(
        select(Quotation).where(Quotation.id == quotation_id), principal
    )
    if lock:
        query = query.with_for_update()
    quotation = (
        await session.execute(
            query.options(selectinload(Quotation.items)).execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if quotation is None:
        raise NotFoundError("Quotation not found.")
    return quotation


async def _family(
    session: AsyncSession, quotation: Quotation, *, lock: bool = False
) -> list[Quotation]:
    """Every revision sharing this quotation's number, oldest first."""
    query = (
        select(Quotation)
        .where(
            Quotation.organization_id == quotation.organization_id,
            Quotation.quotation_number == quotation.quotation_number,
        )
        .order_by(Quotation.revision)
    )
    if lock:
        query = query.with_for_update()
    return list((await session.execute(query)).scalars())


async def _detail(
    session: AsyncSession, principal: Principal, quotation: Quotation
) -> QuotationDetail:
    customer = (
        await session.execute(select(Customer).where(Customer.id == quotation.customer_id))
    ).scalar_one()
    lead_number = None
    if quotation.lead_id is not None:
        lead_number = (
            await session.execute(select(Lead.lead_number).where(Lead.id == quotation.lead_id))
        ).scalar_one_or_none()
    people = [uid for uid in (quotation.created_by, quotation.approved_by) if uid is not None]
    names: dict[uuid.UUID, str] = {}
    if people:
        names = {
            row.id: row.full_name
            for row in (
                await session.execute(select(User.id, User.full_name).where(User.id.in_(people)))
            ).all()
        }
    order_row = (
        await session.execute(
            select(Order.id, Order.order_number).where(Order.quotation_id == quotation.id)
        )
    ).first()
    family = await _family(session, quotation)
    visible = list(
        (
            await session.execute(
                policies.scope_quotations(
                    select(Quotation).where(
                        Quotation.organization_id == quotation.organization_id,
                        Quotation.quotation_number == quotation.quotation_number,
                    ),
                    principal,
                ).order_by(Quotation.revision)
            )
        ).scalars()
    )
    org = await _organization(session, principal)
    today = today_ist()
    actions = policies.quotation_actions(
        principal,
        quotation,
        today=today,
        is_latest_revision=family[-1].id == quotation.id,
        revision_in_progress=any(
            f.status in PREPARING_STATUSES and f.id != quotation.id for f in family
        ),
        number_converted=any(f.status in CONVERTED_STATUSES for f in family),
    )
    base = QuotationRead.model_validate(quotation)
    return QuotationDetail(
        **base.model_dump(),
        is_expired=is_expired(quotation.status, quotation.valid_until, today),
        customer=QuotationCustomer.model_validate(customer),
        lead_number=lead_number,
        created_by_name=names.get(quotation.created_by) if quotation.created_by else None,
        approved_by_name=names.get(quotation.approved_by) if quotation.approved_by else None,
        order_id=order_row.id if order_row else None,
        order_number=order_row.order_number if order_row else None,
        discount_limit_percent=_discount_limit(org),
        revisions=[
            RevisionSummary(
                id=f.id,
                revision=f.revision,
                status=f.status,
                is_expired=is_expired(f.status, f.valid_until, today),
                grand_total=f.grand_total,
                created_at=f.created_at,
                sent_at=f.sent_at,
            )
            for f in visible
        ],
        actions=actions,
    )


async def get_quotation(
    session: AsyncSession, principal: Principal, quotation_id: uuid.UUID
) -> QuotationDetail:
    async with session.begin():
        quotation = await _load_quotation(session, principal, quotation_id)
        return await _detail(session, principal, quotation)


@dataclass(frozen=True, slots=True)
class QuotationFilters:
    q: str | None = None
    status: str = "active"
    customer_id: uuid.UUID | None = None
    lead_id: uuid.UUID | None = None
    sort: str = "created_at"
    descending: bool = True
    page: int = 1
    page_size: int = 20


def _status_condition(status: str, today: date) -> Any:
    sent = QuotationStatus.SENT.value
    if status == "all":
        return None
    if status == "active":
        return Quotation.status != QuotationStatus.SUPERSEDED.value
    if status == "open":
        return or_(
            Quotation.status.in_([s.value for s in PREPARING_STATUSES]),
            and_(Quotation.status == sent, Quotation.valid_until >= today),
        )
    if status == "sent":
        return and_(Quotation.status == sent, Quotation.valid_until >= today)
    if status == "expired":
        return or_(
            Quotation.status == QuotationStatus.EXPIRED.value,
            and_(Quotation.status == sent, Quotation.valid_until < today),
        )
    return Quotation.status == status


async def list_quotations(
    session: AsyncSession, principal: Principal, filters: QuotationFilters
) -> tuple[list[QuotationListItem], int]:
    today = today_ist()
    creator = aliased(User)
    query: Select[Any] = (
        select(Quotation, Customer.full_name, Lead.lead_number, creator.full_name)
        .join(Customer, Customer.id == Quotation.customer_id)
        .outerjoin(Lead, Lead.id == Quotation.lead_id)
        .outerjoin(creator, creator.id == Quotation.created_by)
    )
    query = policies.scope_quotations(query, principal)
    condition = _status_condition(filters.status, today)
    if condition is not None:
        query = query.where(condition)
    if filters.customer_id is not None:
        query = query.where(Quotation.customer_id == filters.customer_id)
    if filters.lead_id is not None:
        query = query.where(Quotation.lead_id == filters.lead_id)
    pattern = like_pattern(filters.q) if filters.q else None
    if filters.q and pattern is not None:
        digits = "".join(ch for ch in filters.q if ch.isdigit())
        matches: list[ColumnElement[bool]] = [
            Quotation.quotation_number.ilike(pattern, escape="\\"),
            Customer.full_name.ilike(pattern, escape="\\"),
        ]
        if len(digits) >= 4:
            matches.append(Customer.phone.contains(digits))
        query = query.where(or_(*matches))

    columns: dict[str, Any] = {
        "created_at": Quotation.created_at,
        "grand_total": Quotation.grand_total,
        "valid_until": Quotation.valid_until,
        "quotation_number": Quotation.quotation_number,
    }
    column = columns[filters.sort]
    ordered = column.desc() if filters.descending else column.asc()
    async with session.begin():
        count = (
            await session.execute(select(func.count()).select_from(query.subquery()))
        ).scalar_one()
        rows = (
            await session.execute(
                query.order_by(ordered, Quotation.quotation_number, Quotation.revision.desc())
                .offset((filters.page - 1) * filters.page_size)
                .limit(filters.page_size)
            )
        ).all()
    items = [
        QuotationListItem(
            id=quotation.id,
            quotation_number=quotation.quotation_number,
            revision=quotation.revision,
            status=quotation.status,
            is_expired=is_expired(quotation.status, quotation.valid_until, today),
            customer_id=quotation.customer_id,
            customer_name=customer_name,
            lead_id=quotation.lead_id,
            lead_number=lead_number,
            currency=quotation.currency,
            grand_total=quotation.grand_total,
            valid_until=quotation.valid_until,
            created_at=quotation.created_at,
            sent_at=quotation.sent_at,
            created_by_name=created_by_name,
        )
        for quotation, customer_name, lead_number, created_by_name in rows
    ]
    return items, int(count)


def _link(quotation: Quotation) -> str:
    return f"/app/quotations/{quotation.id}"


def _label(quotation: Quotation) -> str:
    if quotation.revision > 1:
        return f"{quotation.quotation_number} (rev {quotation.revision})"
    return quotation.quotation_number


async def _notify_owner(
    session: AsyncSession, principal: Principal, quotation: Quotation, content: NotificationContent
) -> None:
    """Tell the salesperson who owns the quotation, unless they did it themselves."""
    if quotation.created_by is not None and quotation.created_by != principal.user_id:
        await engagement.notify_users(
            session, quotation.organization_id, [quotation.created_by], content
        )


async def _supersede_previous(
    session: AsyncSession, principal: Principal, quotation: Quotation
) -> None:
    """Sending a revision replaces the revision the customer has: it can no longer be accepted."""
    for other in await _family(session, quotation, lock=True):
        if other.id == quotation.id:
            continue
        if other.status in CONVERTED_STATUSES:
            raise ConflictError(
                "Another revision of this quotation was already accepted.",
                code="QUOTE_ALREADY_CONVERTED",
            )
        if other.status in (QuotationStatus.SENT.value, QuotationStatus.EXPIRED.value):
            ensure_quotation_transition(other.status, QuotationStatus.SUPERSEDED)
            other.status = QuotationStatus.SUPERSEDED.value
            other.version += 1
            audit.record(
                session,
                organization_id=other.organization_id,
                action="quotation.superseded",
                entity_type="quotation",
                entity_id=other.id,
                actor=principal,
                after={"by_revision": quotation.revision},
            )
    # The old revision must leave 'sent' before the new one enters it (one live revision).
    await session.flush()


async def _announce_sent(session: AsyncSession, quotation: Quotation) -> None:
    customer = (
        await session.execute(select(Customer).where(Customer.id == quotation.customer_id))
    ).scalar_one()
    if customer.user_id is not None:
        await engagement.notify_users(
            session,
            quotation.organization_id,
            [customer.user_id],
            NotificationContent(
                kind="quotation_sent",
                title=f"New quotation {_label(quotation)}",
                body=f"Total {quotation.currency} {quotation.grand_total}, valid until "
                f"{quotation.valid_until.isoformat()}.",
                link=_link(quotation),
                entity_type="quotation",
                entity_id=quotation.id,
            ),
        )
    if customer.email:
        engagement.enqueue_email(
            session,
            quotation.organization_id,
            recipient=customer.email,
            template="quotation_sent",
            payload={
                "customer_name": customer.full_name,
                "quotation_id": str(quotation.id),
                "quotation_number": quotation.quotation_number,
                "revision": quotation.revision,
                "currency": quotation.currency,
                "grand_total": str(quotation.grand_total),
                "valid_until": quotation.valid_until.isoformat(),
                "path": _link(quotation),
            },
        )


async def _transition(
    session: AsyncSession,
    principal: Principal,
    quotation_id: uuid.UUID,
    target: QuotationStatus,
    action: str,
) -> QuotationDetail:
    async with session.begin():
        quotation = await _load_quotation(session, principal, quotation_id, lock=True)
        if target is QuotationStatus.APPROVED:
            if not principal.can("quotation:approve"):
                raise PermissionDeniedError("Only an administrator can approve discounts.")
        elif not policies.can_manage_quotation(principal, quotation):
            raise PermissionDeniedError("You can only manage your own quotations.")

        if (
            target is QuotationStatus.SENT
            and quotation.status == QuotationStatus.DRAFT.value
            and quotation.discount_requires_approval
        ):
            raise ConflictError(
                "This discount needs approval before the quotation can be sent.",
                code="APPROVAL_REQUIRED",
            )
        if target is QuotationStatus.PENDING_APPROVAL and not quotation.discount_requires_approval:
            raise ConflictError(
                "This quotation does not need approval; send it directly.",
                code="APPROVAL_NOT_REQUIRED",
            )
        ensure_quotation_transition(quotation.status, target)
        if target is QuotationStatus.SENT and quotation.valid_until < today_ist():
            raise ConflictError(
                "The validity date has passed. Move it back to draft and change the date.",
                code="QUOTE_EXPIRED",
            )

        before = quotation.status
        now = utcnow()
        if target is QuotationStatus.SENT:
            await _supersede_previous(session, principal, quotation)
            quotation.sent_at = now
        if target is QuotationStatus.APPROVED:
            quotation.approved_by, quotation.approved_at = principal.user_id, now
        if target is QuotationStatus.DRAFT:
            quotation.approved_by, quotation.approved_at = None, None
        quotation.status = target.value
        quotation.version += 1

        if target is QuotationStatus.PENDING_APPROVAL:
            await engagement.notify_role(
                session,
                quotation.organization_id,
                RoleName.ADMIN,
                NotificationContent(
                    kind="quotation_approval",
                    title=f"Discount approval needed: {_label(quotation)}",
                    body=f"Total {quotation.currency} {quotation.grand_total}.",
                    link=_link(quotation),
                    entity_type="quotation",
                    entity_id=quotation.id,
                ),
            )
        if target is QuotationStatus.APPROVED:
            await _notify_owner(
                session,
                principal,
                quotation,
                NotificationContent(
                    kind="quotation_approved",
                    title=f"Discount approved: {_label(quotation)}",
                    body="You can send it to the customer now.",
                    link=_link(quotation),
                    entity_type="quotation",
                    entity_id=quotation.id,
                ),
            )
        if target is QuotationStatus.SENT:
            await _announce_sent(session, quotation)
            if quotation.lead_id is not None:
                await lead_service.record_quotation_sent(
                    session, quotation.lead_id, _label(quotation), principal.user_id
                )
        audit.record(
            session,
            organization_id=principal.organization_id,
            action=action,
            entity_type="quotation",
            entity_id=quotation.id,
            actor=principal,
            before={"status": before},
            after={"status": target.value},
        )
        await session.flush()
    return await get_quotation(session, principal, quotation_id)


async def submit_for_approval(
    session: AsyncSession, principal: Principal, quotation_id: uuid.UUID
) -> QuotationDetail:
    return await _transition(
        session, principal, quotation_id, QuotationStatus.PENDING_APPROVAL, "quotation.submitted"
    )


async def approve(
    session: AsyncSession, principal: Principal, quotation_id: uuid.UUID
) -> QuotationDetail:
    return await _transition(
        session, principal, quotation_id, QuotationStatus.APPROVED, "quotation.approved"
    )


async def return_to_draft(
    session: AsyncSession, principal: Principal, quotation_id: uuid.UUID
) -> QuotationDetail:
    """Withdraw an approval request, or drop an approval to make changes (re-approval needed)."""
    return await _transition(
        session, principal, quotation_id, QuotationStatus.DRAFT, "quotation.returned_to_draft"
    )


async def send(
    session: AsyncSession, principal: Principal, quotation_id: uuid.UUID
) -> QuotationDetail:
    return await _transition(
        session, principal, quotation_id, QuotationStatus.SENT, "quotation.sent"
    )


async def revise(
    session: AsyncSession, principal: Principal, quotation_id: uuid.UUID
) -> QuotationDetail:
    """Start a new draft revision of a sent (or expired, or rejected) quotation.

    The revision keeps the number, customer, lead, owner, products, quantities and discounts,
    and is re-priced from today's catalogue. The old revision stays valid until the new one
    is sent, at which point it is superseded.
    """
    async with session.begin():
        source = await _load_quotation(session, principal, quotation_id, lock=True)
        if not policies.can_manage_quotation(principal, source):
            raise PermissionDeniedError("You can only revise your own quotations.")
        family = await _family(session, source, lock=True)
        if any(f.status in CONVERTED_STATUSES for f in family):
            raise ConflictError(
                "This quotation was already accepted; it cannot be revised.",
                code="QUOTE_ALREADY_CONVERTED",
            )
        if any(f.status in PREPARING_STATUSES for f in family):
            raise ConflictError(
                "A revision of this quotation is already being prepared.",
                code="REVISION_IN_PROGRESS",
            )
        if family[-1].id != source.id:
            raise ConflictError(
                f"Revision {family[-1].revision} is newer; revise that one instead.",
                code="NOT_LATEST_REVISION",
            )
        if source.status not in (
            QuotationStatus.SENT.value,
            QuotationStatus.REJECTED.value,
            QuotationStatus.EXPIRED.value,
        ):
            raise ConflictError(
                "Only sent, expired or rejected quotations can be revised.", code="INVALID_STATE"
            )
        org = await _organization(session, principal)
        priced = await _price_lines(
            session,
            org,
            [
                QuotationLineIn(
                    product_id=item.product_id,
                    quantity=item.quantity,
                    discount_percent=item.discount_percent,
                )
                for item in source.items
            ],
        )
        revision = Quotation(
            organization_id=source.organization_id,
            quotation_number=source.quotation_number,
            revision=family[-1].revision + 1,
            parent_quotation_id=source.id,
            customer_id=source.customer_id,
            lead_id=source.lead_id,
            recommendation_run_id=source.recommendation_run_id,
            valid_until=_default_valid_until(org, today_ist()),
            currency=org.currency,
            notes=source.notes,
            # The owner stays the same so the salesperson keeps seeing the whole history.
            created_by=source.created_by,
        )
        _apply_lines(revision, priced)
        session.add(revision)
        await session.flush()
        audit.record(
            session,
            organization_id=source.organization_id,
            action="quotation.revised",
            entity_type="quotation",
            entity_id=revision.id,
            actor=principal,
            before={"revision": source.revision, "grand_total": source.grand_total},
            after={"revision": revision.revision, "grand_total": revision.grand_total},
        )
        revision_id = revision.id
    return await get_quotation(session, principal, revision_id)


async def reject(
    session: AsyncSession, principal: Principal, quotation_id: uuid.UUID, reason: str
) -> QuotationDetail:
    async with session.begin():
        quotation = await _load_quotation(session, principal, quotation_id, lock=True)
        if not policies.can_decide_quotation(principal, quotation):
            raise PermissionDeniedError("You cannot decide on this quotation.")
        ensure_quotation_transition(quotation.status, QuotationStatus.REJECTED)
        quotation.status = QuotationStatus.REJECTED.value
        quotation.rejected_reason = reason
        quotation.decided_at = utcnow()
        quotation.version += 1
        await _notify_owner(
            session,
            principal,
            quotation,
            NotificationContent(
                kind="quotation_decided",
                title=f"Quotation rejected: {_label(quotation)}",
                body=reason,
                link=_link(quotation),
                entity_type="quotation",
                entity_id=quotation.id,
            ),
        )
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="quotation.rejected",
            entity_type="quotation",
            entity_id=quotation.id,
            actor=principal,
            after={"reason": reason},
        )
        await session.flush()
    return await get_quotation(session, principal, quotation_id)


async def accept(
    session: AsyncSession, principal: Principal, quotation_id: uuid.UUID
) -> tuple[OrderDetail, bool]:
    """Accept a sent quotation and convert it into exactly one order, atomically.

    Returns (order, created). Idempotent: accepting an already-converted quotation returns
    the existing order with created=False. The quotation row lock serialises concurrent
    accepts; the unique index on orders.quotation_id is the database backstop.
    """
    async with session.begin():
        quotation = await _load_quotation(session, principal, quotation_id, lock=True)
        if not policies.can_decide_quotation(principal, quotation):
            raise PermissionDeniedError("You cannot decide on this quotation.")

        if quotation.status == QuotationStatus.CONVERTED.value:
            existing = (
                await session.execute(select(Order.id).where(Order.quotation_id == quotation.id))
            ).scalar_one()
            order_id, created = existing, False
        else:
            ensure_quotation_transition(quotation.status, QuotationStatus.CONVERTED)
            if quotation.valid_until < today_ist():
                raise ConflictError(
                    "This quotation has expired. Ask for a revised quotation.", code="QUOTE_EXPIRED"
                )

            order = Order(
                organization_id=quotation.organization_id,
                order_number=await next_document_number(
                    session, quotation.organization_id, "order"
                ),
                quotation_id=quotation.id,
                customer_id=quotation.customer_id,
                currency=quotation.currency,
                subtotal=quotation.subtotal,
                discount_total=quotation.discount_total,
                tax_total=quotation.tax_total,
                grand_total=quotation.grand_total,
                created_by=principal.user_id,
            )
            session.add(order)
            await session.flush()
            order_items = [
                OrderItem(
                    order_id=order.id,
                    quotation_item_id=item.id,
                    line_no=item.line_no,
                    product_id=item.product_id,
                    sku_snapshot=item.sku_snapshot,
                    description_snapshot=item.description_snapshot,
                    quantity=item.quantity,
                    unit_price=item.unit_price,
                    discount_percent=item.discount_percent,
                    discount_amount=item.discount_amount,
                    tax_rate=item.tax_rate,
                    tax_amount=item.tax_amount,
                    line_total=item.line_total,
                )
                for item in quotation.items
            ]
            session.add_all(order_items)
            await session.flush()

            stocked = set(
                (
                    await session.execute(
                        select(Product.id).where(
                            Product.id.in_([i.product_id for i in order_items]),
                            Product.is_stocked.is_(True),
                        )
                    )
                ).scalars()
            )
            reserved = await inventory.reserve_all_or_nothing(
                session,
                quotation.organization_id,
                [
                    inventory.ReservationLine(
                        order_item_id=i.id, product_id=i.product_id, quantity=i.quantity
                    )
                    for i in order_items
                    if i.product_id in stocked
                ],
                principal.user_id,
            )
            if not reserved:
                order.status = OrderStatus.AWAITING_STOCK.value

            quotation.status = QuotationStatus.CONVERTED.value
            quotation.decided_at = utcnow()
            quotation.version += 1
            await _notify_owner(
                session,
                principal,
                quotation,
                NotificationContent(
                    kind="quotation_decided",
                    title=f"Quotation accepted: {_label(quotation)}",
                    body=f"Order {order.order_number} was created.",
                    link=_link(quotation),
                    entity_type="quotation",
                    entity_id=quotation.id,
                ),
            )
            audit.record(
                session,
                organization_id=quotation.organization_id,
                action="quotation.accepted",
                entity_type="quotation",
                entity_id=quotation.id,
                actor=principal,
                after={
                    "order_id": order.id,
                    "order_number": order.order_number,
                    "stock_reserved": reserved,
                },
            )
            if quotation.lead_id is not None:
                await lead_service.record_conversion(
                    session, quotation.lead_id, order.id, order.order_number, principal.user_id
                )
            order_id, created = order.id, True
    return await get_order(session, principal, order_id), created


# ------------------------------------------------------------------ orders


async def _load_order(
    session: AsyncSession, principal: Principal, order_id: uuid.UUID, *, lock: bool = False
) -> Order:
    query = policies.scope_orders(select(Order).where(Order.id == order_id), principal)
    if lock:
        query = query.with_for_update()
    order = (
        await session.execute(
            query.options(selectinload(Order.items)).execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Order not found.")
    return order


def _order_link(order: Order) -> str:
    return f"/app/orders/{order.id}"


async def _order_detail(session: AsyncSession, principal: Principal, order: Order) -> OrderDetail:
    customer = (
        await session.execute(select(Customer).where(Customer.id == order.customer_id))
    ).scalar_one()
    quotation_row = None
    if order.quotation_id is not None:
        quotation_row = (
            await session.execute(
                select(Quotation.quotation_number, Quotation.revision, Quotation.lead_id).where(
                    Quotation.id == order.quotation_id
                )
            )
        ).first()
    lead_id = quotation_row.lead_id if quotation_row else None
    lead_number = None
    if lead_id is not None:
        lead_number = (
            await session.execute(select(Lead.lead_number).where(Lead.id == lead_id))
        ).scalar_one_or_none()
    payments = list(
        (
            await session.execute(
                select(Payment)
                .where(Payment.order_id == order.id)
                .order_by(Payment.received_at, Payment.created_at)
            )
        ).scalars()
    )
    people = {
        uid
        for uid in (
            order.created_by,
            order.cancelled_by,
            *(p.recorded_by for p in payments),
            *(p.voided_by for p in payments),
        )
        if uid is not None
    }
    names: dict[uuid.UUID, str] = {}
    if people:
        names = {
            row.id: row.full_name
            for row in (
                await session.execute(select(User.id, User.full_name).where(User.id.in_(people)))
            ).all()
        }
    stocked = set(
        (
            await session.execute(
                select(Product.id).where(
                    Product.id.in_([i.product_id for i in order.items]),
                    Product.is_stocked.is_(True),
                )
            )
        ).scalars()
    )
    reserved = await inventory.reserved_units(session, [i.id for i in order.items])

    def name(user_id: uuid.UUID | None) -> str | None:
        return names.get(user_id) if user_id is not None else None

    base = OrderBase.model_validate(order)
    return OrderDetail(
        **base.model_dump(),
        payment_status=payment_status(order.grand_total, order.amount_paid),
        customer=QuotationCustomer.model_validate(customer),
        quotation_number=quotation_row.quotation_number if quotation_row else None,
        quotation_revision=quotation_row.revision if quotation_row else None,
        lead_id=lead_id,
        lead_number=lead_number,
        created_by_name=name(order.created_by),
        cancelled_by_name=name(order.cancelled_by),
        items=[
            OrderItemDetail(
                **OrderItemRead.model_validate(item).model_dump(),
                stocked=item.product_id in stocked,
                reserved_units=reserved.get(item.id, 0) if item.product_id in stocked else None,
            )
            for item in order.items
        ],
        payments=[
            PaymentDetail(
                **PaymentRead.model_validate(p).model_dump(),
                recorded_by_name=name(p.recorded_by),
                voided_by_name=name(p.voided_by),
            )
            for p in payments
        ],
        actions=policies.order_actions(principal, order),
    )


async def get_order(
    session: AsyncSession, principal: Principal, order_id: uuid.UUID
) -> OrderDetail:
    async with session.begin():
        order = await _load_order(session, principal, order_id)
        return await _order_detail(session, principal, order)


@dataclass(frozen=True, slots=True)
class OrderFilters:
    q: str | None = None
    status: str = "open"
    payment: str = "any"
    customer_id: uuid.UUID | None = None
    sort: str = "created_at"
    descending: bool = True
    page: int = 1
    page_size: int = 20


def _payment_condition(payment: str) -> Any:
    if payment == "unpaid":
        return and_(Order.amount_paid == 0, Order.grand_total > 0)
    if payment == "paid":
        return Order.amount_paid >= Order.grand_total
    if payment == "partially_paid":
        return and_(Order.amount_paid > 0, Order.amount_paid < Order.grand_total)
    if payment == "outstanding":
        return Order.amount_paid < Order.grand_total
    return None


async def list_orders(
    session: AsyncSession, principal: Principal, filters: OrderFilters
) -> tuple[list[OrderListItem], int]:
    creator = aliased(User)
    query: Select[Any] = (
        select(
            Order,
            Customer.full_name,
            Quotation.quotation_number,
            Quotation.revision,
            creator.full_name,
        )
        .join(Customer, Customer.id == Order.customer_id)
        .outerjoin(Quotation, Quotation.id == Order.quotation_id)
        .outerjoin(creator, creator.id == Order.created_by)
    )
    query = policies.scope_orders(query, principal)
    if filters.status == "open":
        query = query.where(Order.status.in_([s.value for s in OPEN_ORDER_STATUSES]))
    elif filters.status != "all":
        query = query.where(Order.status == filters.status)
    payment = _payment_condition(filters.payment)
    if payment is not None:
        query = query.where(payment, Order.status != OrderStatus.CANCELLED.value)
    if filters.customer_id is not None:
        query = query.where(Order.customer_id == filters.customer_id)
    pattern = like_pattern(filters.q) if filters.q else None
    if filters.q and pattern is not None:
        digits = "".join(ch for ch in filters.q if ch.isdigit())
        matches: list[ColumnElement[bool]] = [
            Order.order_number.ilike(pattern, escape="\\"),
            Customer.full_name.ilike(pattern, escape="\\"),
            Quotation.quotation_number.ilike(pattern, escape="\\"),
        ]
        if len(digits) >= 4:
            matches.append(Customer.phone.contains(digits))
        query = query.where(or_(*matches))

    columns: dict[str, Any] = {
        "created_at": Order.created_at,
        "grand_total": Order.grand_total,
        "balance_due": Order.balance_due,
        "order_number": Order.order_number,
    }
    column = columns[filters.sort]
    ordered = column.desc() if filters.descending else column.asc()
    async with session.begin():
        count = (
            await session.execute(select(func.count()).select_from(query.subquery()))
        ).scalar_one()
        rows = (
            await session.execute(
                query.order_by(ordered, Order.order_number.desc())
                .offset((filters.page - 1) * filters.page_size)
                .limit(filters.page_size)
            )
        ).all()
    items = [
        OrderListItem(
            id=order.id,
            order_number=order.order_number,
            status=order.status,
            payment_status=payment_status(order.grand_total, order.amount_paid),
            customer_id=order.customer_id,
            customer_name=customer_name,
            quotation_id=order.quotation_id,
            quotation_number=quotation_number,
            quotation_revision=quotation_revision,
            currency=order.currency,
            grand_total=order.grand_total,
            amount_paid=order.amount_paid,
            balance_due=order.balance_due,
            created_at=order.created_at,
            created_by_name=created_by_name,
        )
        for order, customer_name, quotation_number, quotation_revision, created_by_name in rows
    ]
    return items, int(count)


async def _notify_customer(
    session: AsyncSession, order: Order, content: NotificationContent
) -> Customer:
    customer = (
        await session.execute(select(Customer).where(Customer.id == order.customer_id))
    ).scalar_one()
    if customer.user_id is not None:
        await engagement.notify_users(session, order.organization_id, [customer.user_id], content)
    return customer


async def cancel_order(
    session: AsyncSession, principal: Principal, order_id: uuid.UUID, reason: str
) -> OrderDetail:
    async with session.begin():
        order = await _load_order(session, principal, order_id, lock=True)
        if order.status == OrderStatus.SCHEDULED.value:
            raise ConflictError(
                "Cancel the booked installation visit first.", code="ORDER_HAS_VISIT"
            )
        ensure_order_transition(order.status, OrderStatus.CANCELLED)
        if order.amount_paid > 0:
            raise ConflictError(
                "Void the recorded payments before cancelling (refunds are handled outside "
                "the system).",
                code="ORDER_HAS_PAYMENTS",
            )
        released = await inventory.release_for_order_items(
            session, order.organization_id, [i.id for i in order.items], principal.user_id
        )
        before = order.status
        order.status = OrderStatus.CANCELLED.value
        order.cancel_reason = reason
        order.cancelled_at = utcnow()
        order.cancelled_by = principal.user_id
        order.version += 1
        content = NotificationContent(
            kind="order_cancelled",
            title=f"Order {order.order_number} cancelled",
            body=reason,
            link=_order_link(order),
            entity_type="order",
            entity_id=order.id,
        )
        customer = await _notify_customer(session, order, content)
        if order.created_by is not None and order.created_by != principal.user_id:
            await engagement.notify_users(
                session, order.organization_id, [order.created_by], content
            )
        if customer.email:
            engagement.enqueue_email(
                session,
                order.organization_id,
                recipient=customer.email,
                template="order_cancelled",
                payload={
                    "customer_name": customer.full_name,
                    "order_number": order.order_number,
                    "reason": reason,
                    "path": _order_link(order),
                },
            )
        audit.record(
            session,
            organization_id=order.organization_id,
            action="order.cancelled",
            entity_type="order",
            entity_id=order.id,
            actor=principal,
            before={"status": before},
            after={"status": order.status, "reason": reason, "units_released": released},
        )
        await session.flush()
    return await get_order(session, principal, order_id)


async def reserve_stock(
    session: AsyncSession, principal: Principal, order_id: uuid.UUID
) -> OrderDetail:
    """Try again to reserve stock for an order that was waiting for it (all or nothing)."""
    async with session.begin():
        order = await _load_order(session, principal, order_id, lock=True)
        ensure_order_transition(order.status, OrderStatus.CONFIRMED)
        stocked = set(
            (
                await session.execute(
                    select(Product.id).where(
                        Product.id.in_([i.product_id for i in order.items]),
                        Product.is_stocked.is_(True),
                    )
                )
            ).scalars()
        )
        already = await inventory.reserved_units(session, [i.id for i in order.items])
        lines = [
            inventory.ReservationLine(
                order_item_id=i.id, product_id=i.product_id, quantity=i.quantity
            )
            for i in order.items
            if i.product_id in stocked and already.get(i.id, 0) == 0
        ]
        if not await inventory.reserve_all_or_nothing(
            session, order.organization_id, lines, principal.user_id
        ):
            raise ConflictError(
                "There is still not enough stock for every item. Receive stock first.",
                code="STOCK_UNAVAILABLE",
            )
        order.status = OrderStatus.CONFIRMED.value
        order.version += 1
        if order.created_by is not None and order.created_by != principal.user_id:
            await engagement.notify_users(
                session,
                order.organization_id,
                [order.created_by],
                NotificationContent(
                    kind="order_stock_reserved",
                    title=f"Stock reserved for {order.order_number}",
                    body="The order is confirmed and can be scheduled.",
                    link=_order_link(order),
                    entity_type="order",
                    entity_id=order.id,
                ),
            )
        audit.record(
            session,
            organization_id=order.organization_id,
            action="order.stock_reserved",
            entity_type="order",
            entity_id=order.id,
            actor=principal,
            before={"status": OrderStatus.AWAITING_STOCK.value},
            after={"status": order.status, "lines": len(lines)},
        )
        await session.flush()
    return await get_order(session, principal, order_id)


#: Allowance for clock differences between the browser and the server.
FUTURE_TOLERANCE = timedelta(minutes=5)


async def record_payment(
    session: AsyncSession,
    principal: Principal,
    order_id: uuid.UUID,
    payload: PaymentCreate,
    idempotency_key: str | None,
) -> tuple[Payment, bool]:
    """Record a payment the business has received. Replaying the same Idempotency-Key
    returns the original payment instead of recording it twice."""
    async with session.begin():
        order = await _load_order(session, principal, order_id, lock=True)
        if idempotency_key:
            existing = (
                await session.execute(
                    select(Payment).where(
                        Payment.organization_id == order.organization_id,
                        Payment.idempotency_key == idempotency_key,
                    )
                )
            ).scalar_one_or_none()
            if existing is not None:
                if existing.order_id != order.id or existing.amount != payload.amount:
                    raise ConflictError(
                        "This Idempotency-Key was already used for a different payment.",
                        code="IDEMPOTENCY_KEY_REUSED",
                    )
                return existing, False
        if order.status == OrderStatus.CANCELLED.value:
            raise ConflictError(
                "Payments cannot be recorded on a cancelled order.", code="ORDER_CANCELLED"
            )
        now = utcnow()
        received_at = payload.received_at or now
        if received_at.tzinfo is None:
            raise BusinessRuleError(
                "The payment time must include a time zone.", code="PAYMENT_DATE_INVALID"
            )
        if received_at > now + FUTURE_TOLERANCE:
            raise BusinessRuleError(
                "A payment cannot be dated in the future.", code="PAYMENT_DATE_IN_FUTURE"
            )
        balance = order.grand_total - order.amount_paid
        if payload.amount > balance:
            raise BusinessRuleError(
                f"The payment exceeds the balance due ({balance}).", code="OVERPAYMENT"
            )
        payment = Payment(
            organization_id=order.organization_id,
            payment_number=await next_document_number(session, order.organization_id, "payment"),
            order_id=order.id,
            amount=payload.amount,
            method=payload.method,
            reference=payload.reference,
            received_at=received_at,
            recorded_by=principal.user_id,
            idempotency_key=idempotency_key,
        )
        session.add(payment)
        order.amount_paid = order.amount_paid + payload.amount
        order.version += 1
        await session.flush()
        new_balance = order.grand_total - order.amount_paid
        customer = await _notify_customer(
            session,
            order,
            NotificationContent(
                kind="payment_recorded",
                title=f"Payment received for {order.order_number}",
                body=f"{order.currency} {payload.amount} ({payload.method.replace('_', ' ')}). "
                f"Balance due: {order.currency} {new_balance}.",
                link=_order_link(order),
                entity_type="order",
                entity_id=order.id,
            ),
        )
        if customer.email:
            engagement.enqueue_email(
                session,
                order.organization_id,
                recipient=customer.email,
                template="payment_receipt",
                payload={
                    "customer_name": customer.full_name,
                    "order_number": order.order_number,
                    "payment_number": payment.payment_number,
                    "amount": str(payload.amount),
                    "method": payload.method,
                    "received_at": received_at.isoformat(),
                    "balance_due": str(new_balance),
                    "currency": order.currency,
                    "path": _order_link(order),
                },
            )
        audit.record(
            session,
            organization_id=order.organization_id,
            action="payment.recorded",
            entity_type="payment",
            entity_id=payment.id,
            actor=principal,
            after={"order_id": order.id, "amount": payload.amount, "method": payload.method},
        )
        await session.refresh(payment)
    return payment, True


async def void_payment(
    session: AsyncSession, principal: Principal, payment_id: uuid.UUID, reason: str
) -> OrderDetail:
    """Reverse a mistaken or bounced payment. The row stays (with who, when and why); the
    order's paid amount goes down by the same amount in the same transaction."""
    async with session.begin():
        found = (
            await session.execute(
                select(Payment.order_id).where(
                    Payment.id == payment_id,
                    Payment.organization_id == principal.organization_id,
                )
            )
        ).scalar_one_or_none()
        if found is None:
            raise NotFoundError("Payment not found.")
        # Lock the order first, as recording a payment does, so the two never deadlock.
        order = await _load_order(session, principal, found, lock=True)
        payment = (
            await session.execute(
                select(Payment)
                .where(Payment.id == payment_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        if payment.status != "recorded":
            raise ConflictError("This payment was already voided.", code="PAYMENT_ALREADY_VOIDED")
        if order.status == OrderStatus.CANCELLED.value:
            raise ConflictError("The order is cancelled.", code="ORDER_CANCELLED")
        payment.status = "voided"
        payment.void_reason = reason
        payment.voided_at = utcnow()
        payment.voided_by = principal.user_id
        order.amount_paid = order.amount_paid - payment.amount
        order.version += 1
        audit.record(
            session,
            organization_id=order.organization_id,
            action="payment.voided",
            entity_type="payment",
            entity_id=payment.id,
            actor=principal,
            before={"status": "recorded", "amount": payment.amount},
            after={"status": "voided", "reason": reason},
        )
        await session.flush()
        order_id = order.id
    return await get_order(session, principal, order_id)


async def close_order(
    session: AsyncSession, principal: Principal, order_id: uuid.UUID
) -> OrderDetail:
    """Close an installed order once every rupee has been received."""
    async with session.begin():
        order = await _load_order(session, principal, order_id, lock=True)
        ensure_order_transition(order.status, OrderStatus.CLOSED)
        if order.amount_paid < order.grand_total:
            raise ConflictError(
                "Record the remaining payment before closing the order.", code="ORDER_NOT_PAID"
            )
        order.status = OrderStatus.CLOSED.value
        order.version += 1
        audit.record(
            session,
            organization_id=order.organization_id,
            action="order.closed",
            entity_type="order",
            entity_id=order.id,
            actor=principal,
            before={"status": OrderStatus.INSTALLED.value},
            after={"status": order.status},
        )
        await session.flush()
    return await get_order(session, principal, order_id)


# ------------------------------------------------------------------ used by field service


@dataclass(frozen=True, slots=True)
class FulfilmentItem:
    id: uuid.UUID
    line_no: int
    product_id: uuid.UUID
    sku: str
    description: str
    quantity: Decimal


@dataclass(frozen=True, slots=True)
class FulfilmentOrder:
    """What an installation needs to know about an order (no prices)."""

    id: uuid.UUID
    organization_id: uuid.UUID
    order_number: str
    customer_id: uuid.UUID
    status: str
    created_by: uuid.UUID | None
    items: tuple[FulfilmentItem, ...]


async def fulfilment_order(
    session: AsyncSession,
    organization_id: uuid.UUID,
    order_id: uuid.UUID,
    *,
    scope: Principal | None = None,
    lock: bool = False,
) -> FulfilmentOrder:
    """Load an order inside the caller's transaction. With `scope`, only an order that
    principal may see is found (404 otherwise); without it the caller has already checked
    access (e.g. a technician assigned to the order's visit). Lock it before the visit."""
    query = select(Order).where(Order.id == order_id, Order.organization_id == organization_id)
    if scope is not None:
        query = policies.scope_orders(query, scope)
    if lock:
        query = query.with_for_update()
    order = (
        await session.execute(
            query.options(selectinload(Order.items)).execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Order not found.")
    return FulfilmentOrder(
        id=order.id,
        organization_id=order.organization_id,
        order_number=order.order_number,
        customer_id=order.customer_id,
        status=order.status,
        created_by=order.created_by,
        items=tuple(
            FulfilmentItem(
                id=i.id,
                line_no=i.line_no,
                product_id=i.product_id,
                sku=i.sku_snapshot,
                description=i.description_snapshot,
                quantity=i.quantity,
            )
            for i in order.items
        ),
    )


async def advance_fulfilment(
    session: AsyncSession,
    organization_id: uuid.UUID,
    order_id: uuid.UUID,
    target: OrderStatus,
    *,
    actor: Principal,
    reason: str,
) -> None:
    """Move an order along its installation path (confirmed ⇄ scheduled → installing →
    installed) in the caller's transaction. Rejects transitions the order does not allow."""
    order = (
        await session.execute(
            select(Order)
            .where(Order.id == order_id, Order.organization_id == organization_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Order not found.")
    if order.status == target.value:
        return
    ensure_order_transition(order.status, target)
    before = order.status
    order.status = target.value
    order.version += 1
    audit.record(
        session,
        organization_id=organization_id,
        action="order.status_changed",
        entity_type="order",
        entity_id=order.id,
        actor=actor,
        before={"status": before},
        after={"status": order.status, "reason": reason},
    )
    await session.flush()
