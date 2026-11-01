from __future__ import annotations

import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import service as audit
from app.core.errors import ConflictError, NotFoundError
from app.crm.models import Customer
from app.crm.schemas import CustomerCreate
from app.identity.principal import Principal


async def create_customer(
    session: AsyncSession, principal: Principal, payload: CustomerCreate
) -> Customer:
    async with session.begin():
        conditions = []
        if payload.phone:
            conditions.append(Customer.phone == payload.phone)
        if payload.email:
            conditions.append(Customer.email == payload.email)
        duplicate = (
            await session.execute(
                select(Customer.id).where(
                    Customer.organization_id == principal.organization_id,
                    Customer.anonymized_at.is_(None),
                    or_(*conditions),
                )
            )
        ).first()
        if duplicate:
            raise ConflictError(
                "A customer with this phone or email already exists.", code="DUPLICATE_CUSTOMER"
            )
        customer = Customer(organization_id=principal.organization_id, **payload.model_dump())
        session.add(customer)
        await session.flush()
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="customer.created",
            entity_type="customer",
            entity_id=customer.id,
            actor=principal,
        )
        await session.refresh(customer)
    return customer


async def list_customers(
    session: AsyncSession, principal: Principal, q: str | None
) -> list[Customer]:
    async with session.begin():
        query = (
            select(Customer)
            .where(
                Customer.organization_id == principal.organization_id,
                Customer.anonymized_at.is_(None),
            )
            .order_by(Customer.created_at.desc())
            .limit(100)
        )
        if q:
            # Escape LIKE wildcards so user input is matched literally.
            needle = q.strip()[:100].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{needle}%"
            query = query.where(
                or_(
                    Customer.full_name.ilike(pattern, escape="\\"),
                    Customer.phone.ilike(pattern, escape="\\"),
                    Customer.email.ilike(pattern, escape="\\"),
                )
            )
        return list((await session.execute(query)).scalars())


async def get_customer(
    session: AsyncSession, principal: Principal, customer_id: uuid.UUID
) -> Customer:
    """Staff with customer:read see any customer in their organisation; a customer sees only
    their own record. Anything else is reported as 'not found' (no existence leak)."""
    allowed = principal.can("customer:read") or principal.customer_id == customer_id
    async with session.begin():
        customer = (
            await session.execute(
                select(Customer).where(
                    Customer.id == customer_id,
                    Customer.organization_id == principal.organization_id,
                )
            )
        ).scalar_one_or_none()
    if customer is None or not allowed:
        raise NotFoundError("Customer not found.")
    return customer
