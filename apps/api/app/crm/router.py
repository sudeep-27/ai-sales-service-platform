from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import SessionDep
from app.crm import service
from app.crm.schemas import CustomerCreate, CustomerRead
from app.identity.dependencies import PrincipalDep, require
from app.identity.principal import Principal

router = APIRouter(prefix="/customers", tags=["customers"])


@router.get("", response_model=list[CustomerRead])
async def list_customers(
    principal: Annotated[Principal, Depends(require("customer:read"))],
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> list[CustomerRead]:
    return [
        CustomerRead.model_validate(c) for c in await service.list_customers(session, principal, q)
    ]


@router.post("", response_model=CustomerRead, status_code=status.HTTP_201_CREATED)
async def create_customer(
    payload: CustomerCreate,
    principal: Annotated[Principal, Depends(require("customer:write"))],
    session: SessionDep,
) -> CustomerRead:
    return CustomerRead.model_validate(await service.create_customer(session, principal, payload))


@router.get("/{customer_id}", response_model=CustomerRead)
async def get_customer(
    customer_id: uuid.UUID, principal: PrincipalDep, session: SessionDep
) -> CustomerRead:
    """Staff with customer:read, or the customer themself (checked in the service)."""
    return CustomerRead.model_validate(await service.get_customer(session, principal, customer_id))
