from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import AwareDatetime

from app.api.deps import SessionDep
from app.core.schemas import OffsetPage
from app.fieldservice import service
from app.fieldservice.schemas import (
    AssetDetail,
    AssetListItem,
    InstallationCreate,
    MaintenanceDueItem,
    MaintenanceRead,
    MaintenanceSkip,
    MaintenanceStatusFilter,
    OrderInstallation,
    TechnicianOption,
    VisitCancel,
    VisitComplete,
    VisitCreate,
    VisitDetail,
    VisitListItem,
    VisitReschedule,
    VisitRevisit,
    VisitSort,
    VisitStatusFilter,
    WarrantyFilter,
)
from app.identity.dependencies import require
from app.identity.principal import Principal

router = APIRouter(tags=["field service"])

VisitReader = Annotated[Principal, Depends(require("appointment:read"))]
VisitPlanner = Annotated[Principal, Depends(require("appointment:write"))]
VisitWorker = Annotated[Principal, Depends(require("appointment:work"))]
AssetReader = Annotated[Principal, Depends(require("asset:read"))]


@router.get("/technicians", response_model=list[TechnicianOption])
async def list_technicians(
    principal: VisitPlanner,
    session: SessionDep,
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
    exclude_visit: uuid.UUID | None = None,
) -> list[TechnicianOption]:
    """Active technicians. With `start` and `end`, each is marked `busy` when already booked
    on an overlapping visit (`exclude_visit` ignores the visit being rescheduled)."""
    return await service.list_technicians(
        session, principal, start=start, end=end, exclude_visit=exclude_visit
    )


@router.get("/appointments", response_model=OffsetPage[VisitListItem])
async def list_visits(
    principal: VisitReader,
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    visit_status: Annotated[VisitStatusFilter, Query(alias="status")] = "open",
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    technician_id: uuid.UUID | None = None,
    order_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    sort: VisitSort = "scheduled_start",
    direction: Annotated[Literal["asc", "desc"], Query(alias="dir")] = "asc",
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> OffsetPage[VisitListItem]:
    """Admins see every visit, a sales executive the visits for their orders, a technician
    the visits they are on, a customer their own. `from`/`to` are IST calendar days."""
    items, total = await service.list_visits(
        session,
        principal,
        service.VisitFilters(
            q=q,
            status=visit_status,
            date_from=date_from,
            date_to=date_to,
            technician_id=technician_id,
            order_id=order_id,
            customer_id=customer_id,
            sort=sort,
            descending=direction == "desc",
            page=page,
            page_size=page_size,
        ),
    )
    return OffsetPage[VisitListItem](items=items, total=total, page=page, page_size=page_size)


@router.post("/appointments", response_model=VisitDetail, status_code=status.HTTP_201_CREATED)
async def schedule_installation(
    payload: InstallationCreate, principal: VisitPlanner, session: SessionDep
) -> VisitDetail:
    """Book the installation visit for an order (stock must be reserved). The order moves to
    'scheduled'. Overlapping bookings for a technician are refused (409 TECHNICIAN_UNAVAILABLE)."""
    return await service.schedule_installation(session, principal, payload)


@router.get("/appointments/{visit_id}", response_model=VisitDetail)
async def get_visit(
    visit_id: uuid.UUID, principal: VisitReader, session: SessionDep
) -> VisitDetail:
    return await service.get_visit(session, principal, visit_id)


@router.post("/appointments/{visit_id}/reschedule", response_model=VisitDetail)
async def reschedule(
    visit_id: uuid.UUID, payload: VisitReschedule, principal: VisitPlanner, session: SessionDep
) -> VisitDetail:
    return await service.reschedule(session, principal, visit_id, payload)


@router.post("/appointments/{visit_id}/cancel", response_model=VisitDetail)
async def cancel(
    visit_id: uuid.UUID, payload: VisitCancel, principal: VisitPlanner, session: SessionDep
) -> VisitDetail:
    return await service.cancel(session, principal, visit_id, payload.reason)


@router.post("/appointments/{visit_id}/en-route", response_model=VisitDetail)
async def mark_en_route(
    visit_id: uuid.UUID, principal: VisitWorker, session: SessionDep
) -> VisitDetail:
    return await service.mark_en_route(session, principal, visit_id)


@router.post("/appointments/{visit_id}/start", response_model=VisitDetail)
async def start(visit_id: uuid.UUID, principal: VisitWorker, session: SessionDep) -> VisitDetail:
    return await service.start(session, principal, visit_id)


@router.post("/appointments/{visit_id}/complete", response_model=VisitDetail)
async def complete(
    visit_id: uuid.UUID, payload: VisitComplete, principal: VisitWorker, session: SessionDep
) -> VisitDetail:
    """Finish the installation: stock is issued, products are registered to the customer with
    serial numbers, warranties and maintenance dates, and the order becomes 'installed'."""
    return await service.complete(session, principal, visit_id, payload)


@router.post("/appointments/{visit_id}/revisit", response_model=VisitDetail)
async def revisit(
    visit_id: uuid.UUID, payload: VisitRevisit, principal: VisitWorker, session: SessionDep
) -> VisitDetail:
    return await service.revisit(session, principal, visit_id, payload.reason)


@router.get("/orders/{order_id}/installation", response_model=OrderInstallation)
async def order_installation(
    order_id: uuid.UUID, principal: VisitReader, session: SessionDep
) -> OrderInstallation:
    """The order's visits and whether another installation visit can be booked now."""
    return await service.order_installation(session, principal, order_id)


@router.get("/assets", response_model=OffsetPage[AssetListItem])
async def list_assets(
    principal: AssetReader,
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    customer_id: uuid.UUID | None = None,
    warranty: WarrantyFilter = "any",
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> OffsetPage[AssetListItem]:
    """Installed products: staff see all, a customer their own. Search covers product, SKU,
    customer, order number and serial number."""
    items, total = await service.list_assets(
        session,
        principal,
        service.AssetFilters(
            q=q, customer_id=customer_id, warranty=warranty, page=page, page_size=page_size
        ),
    )
    return OffsetPage[AssetListItem](items=items, total=total, page=page, page_size=page_size)


@router.get("/assets/{asset_id}", response_model=AssetDetail)
async def get_asset(
    asset_id: uuid.UUID, principal: AssetReader, session: SessionDep
) -> AssetDetail:
    return await service.get_asset(session, principal, asset_id)


@router.get("/maintenance", response_model=OffsetPage[MaintenanceDueItem])
async def list_maintenance(
    principal: VisitPlanner,
    session: SessionDep,
    maintenance_status: Annotated[MaintenanceStatusFilter, Query(alias="status")] = "due",
    within_days: Annotated[int, Query(ge=1, le=365)] = 30,
    q: Annotated[str | None, Query(max_length=100)] = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> OffsetPage[MaintenanceDueItem]:
    """Maintenance to plan, earliest first. `due` (default): not booked yet and due within
    `within_days` days, overdue included."""
    items, total = await service.list_maintenance(
        session,
        principal,
        service.MaintenanceFilters(
            status=maintenance_status,
            within_days=within_days,
            q=q,
            page=page,
            page_size=page_size,
        ),
    )
    return OffsetPage[MaintenanceDueItem](items=items, total=total, page=page, page_size=page_size)


@router.post(
    "/maintenance/{schedule_id}/visits",
    response_model=VisitDetail,
    status_code=status.HTTP_201_CREATED,
)
async def book_maintenance(
    schedule_id: uuid.UUID, payload: VisitCreate, principal: VisitPlanner, session: SessionDep
) -> VisitDetail:
    """Book a maintenance visit at the product's site. Completing it marks the task done
    and plans the next one from the product's maintenance interval."""
    return await service.book_maintenance(session, principal, schedule_id, payload)


@router.post("/maintenance/{schedule_id}/skip", response_model=MaintenanceRead)
async def skip_maintenance(
    schedule_id: uuid.UUID, payload: MaintenanceSkip, principal: VisitPlanner, session: SessionDep
) -> MaintenanceRead:
    """Skip this round (with a reason); the next one is planned."""
    return await service.skip_maintenance(session, principal, schedule_id, payload.reason)
