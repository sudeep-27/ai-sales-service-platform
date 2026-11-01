from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import SessionDep
from app.core.schemas import OffsetPage
from app.identity.dependencies import require
from app.identity.principal import Principal
from app.inventory import service
from app.inventory.models import StockLevel
from app.inventory.schemas import (
    LocationCreate,
    LocationRead,
    MovementRead,
    MovementType,
    StockAdjustment,
    StockLevelRead,
    StockReceipt,
    StockRow,
    StockSort,
    StockStatusFilter,
)

router = APIRouter(prefix="/inventory", tags=["inventory"])
InventoryReader = Annotated[Principal, Depends(require("inventory:read"))]
InventoryManager = Annotated[Principal, Depends(require("inventory:manage"))]


def _read(level: StockLevel) -> StockLevelRead:
    return StockLevelRead(
        product_id=level.product_id,
        location_id=level.location_id,
        on_hand=level.on_hand,
        reserved=level.reserved,
        available=level.available,
    )


@router.get("/levels", response_model=list[StockLevelRead])
async def list_levels(principal: InventoryReader, session: SessionDep) -> list[StockLevelRead]:
    return [_read(level) for level in await service.list_levels(session, principal.organization_id)]


@router.post("/locations", response_model=LocationRead, status_code=status.HTTP_201_CREATED)
async def create_location(
    payload: LocationCreate, principal: InventoryManager, session: SessionDep
) -> LocationRead:
    return LocationRead.model_validate(await service.create_location(session, principal, payload))


@router.post("/receipts", response_model=StockLevelRead, status_code=status.HTTP_201_CREATED)
async def receive(
    payload: StockReceipt, principal: InventoryManager, session: SessionDep
) -> StockLevelRead:
    return _read(await service.receive(session, principal, payload))


@router.post("/adjustments", response_model=StockLevelRead, status_code=status.HTTP_201_CREATED)
async def adjust(
    payload: StockAdjustment, principal: InventoryManager, session: SessionDep
) -> StockLevelRead:
    return _read(await service.adjust(session, principal, payload))


@router.get("/stock", response_model=OffsetPage[StockRow])
async def list_stock(
    principal: InventoryReader,
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    category_id: uuid.UUID | None = None,
    stock_status: Annotated[StockStatusFilter, Query(alias="status")] = "all",
    sort: StockSort = "name",
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> OffsetPage[StockRow]:
    """Stock per product (summed over locations). `status=low` lists low-stock alerts."""
    rows, total = await service.list_stock(
        session,
        principal.organization_id,
        q=q,
        category_id=category_id,
        status=stock_status,
        sort=sort,
        page=page,
        page_size=page_size,
    )
    return OffsetPage[StockRow](items=rows, total=total, page=page, page_size=page_size)


@router.get("/movements", response_model=OffsetPage[MovementRead])
async def list_movements(
    principal: InventoryReader,
    session: SessionDep,
    product_id: uuid.UUID | None = None,
    movement_type: MovementType | None = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> OffsetPage[MovementRead]:
    """Stock movement history (newest first), optionally for one product."""
    rows, total = await service.list_movements(
        session,
        principal.organization_id,
        product_id=product_id,
        movement_type=movement_type,
        page=page,
        page_size=page_size,
    )
    return OffsetPage[MovementRead](items=rows, total=total, page=page, page_size=page_size)


@router.get("/locations", response_model=list[LocationRead])
async def list_locations(principal: InventoryReader, session: SessionDep) -> list[LocationRead]:
    locations = await service.list_locations(session, principal.organization_id)
    return [LocationRead.model_validate(location) for location in locations]
