from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import SessionDep
from app.core.schemas import OffsetPage
from app.crm import lead_service as service
from app.crm.lead_schemas import (
    ActivityCreate,
    Assignee,
    AssignRequest,
    LeadCreate,
    LeadDetail,
    LeadListItem,
    LeadSort,
    LeadSummary,
    LeadUpdate,
    StatusChange,
)
from app.identity.dependencies import require
from app.identity.principal import Principal

router = APIRouter(prefix="/leads", tags=["leads"])
LeadReader = Annotated[Principal, Depends(require("lead:read"))]
LeadWriter = Annotated[Principal, Depends(require("lead:write"))]
StatusFilter = Literal[
    "open", "all", "new", "contacted", "qualified", "site_survey", "quoted", "won", "lost"
]


@router.get("", response_model=OffsetPage[LeadListItem])
async def list_leads(
    principal: LeadReader,
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    lead_status: Annotated[StatusFilter, Query(alias="status")] = "open",
    category: Annotated[str | None, Query(max_length=80, pattern=r"^[a-z0-9-]+$")] = None,
    owner: Annotated[
        str, Query(max_length=40, description="all, me, unassigned or a user id")
    ] = "all",
    overdue: bool = False,
    sort: LeadSort = "score",
    direction: Annotated[Literal["asc", "desc"], Query(alias="dir")] = "desc",
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> OffsetPage[LeadListItem]:
    """Admins see every lead; a sales executive sees their own and unassigned leads."""
    items, total = await service.list_leads(
        session,
        principal,
        service.LeadFilters(
            q=q,
            status=lead_status,
            category=category,
            owner=owner,
            overdue=overdue,
            sort=sort,
            descending=direction == "desc",
            page=page,
            page_size=page_size,
        ),
    )
    return OffsetPage[LeadListItem](items=items, total=total, page=page, page_size=page_size)


@router.get("/summary", response_model=LeadSummary)
async def lead_summary(principal: LeadReader, session: SessionDep) -> LeadSummary:
    """Dashboard figures: a sales executive's own pipeline, or the whole team for admins."""
    return await service.summary(session, principal)


@router.get("/assignees", response_model=list[Assignee])
async def list_assignees(principal: LeadReader, session: SessionDep) -> list[Assignee]:
    return await service.list_assignees(session, principal)


@router.post("", response_model=LeadDetail, status_code=status.HTTP_201_CREATED)
async def create_lead(
    payload: LeadCreate, principal: LeadWriter, session: SessionDep
) -> LeadDetail:
    lead_id = await service.create_lead(session, principal, payload)
    return await service.get_lead(session, principal, lead_id)


@router.get("/{lead_id}", response_model=LeadDetail)
async def get_lead(lead_id: uuid.UUID, principal: LeadReader, session: SessionDep) -> LeadDetail:
    return await service.get_lead(session, principal, lead_id)


@router.patch("/{lead_id}", response_model=LeadDetail)
async def update_lead(
    lead_id: uuid.UUID, payload: LeadUpdate, principal: LeadWriter, session: SessionDep
) -> LeadDetail:
    await service.update_lead(session, principal, lead_id, payload)
    return await service.get_lead(session, principal, lead_id)


@router.post("/{lead_id}/status", response_model=LeadDetail)
async def change_status(
    lead_id: uuid.UUID, payload: StatusChange, principal: LeadWriter, session: SessionDep
) -> LeadDetail:
    await service.change_status(session, principal, lead_id, payload)
    return await service.get_lead(session, principal, lead_id)


@router.post("/{lead_id}/assign", response_model=LeadDetail)
async def assign_lead(
    lead_id: uuid.UUID, payload: AssignRequest, principal: LeadWriter, session: SessionDep
) -> LeadDetail:
    """Admins (lead:assign) assign anyone who sells; a salesperson can only claim an
    unassigned lead for themself."""
    await service.assign_lead(session, principal, lead_id, payload.user_id)
    return await service.get_lead(session, principal, lead_id)


@router.post(
    "/{lead_id}/activities", response_model=LeadDetail, status_code=status.HTTP_201_CREATED
)
async def add_activity(
    lead_id: uuid.UUID, payload: ActivityCreate, principal: LeadWriter, session: SessionDep
) -> LeadDetail:
    await service.add_activity(session, principal, lead_id, payload)
    return await service.get_lead(session, principal, lead_id)
