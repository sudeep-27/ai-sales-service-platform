from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.core.schemas import InputModel, OutputModel

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


class LocationCreate(InputModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    type: Literal["warehouse", "van"] = "warehouse"


class LocationRead(OutputModel):
    id: uuid.UUID
    name: str
    type: str


class StockReceipt(InputModel):
    product_id: uuid.UUID
    location_id: uuid.UUID
    quantity: int = Field(gt=0, le=100_000)
    reason: Reason | None = None


class StockAdjustment(InputModel):
    product_id: uuid.UUID
    location_id: uuid.UUID
    #: Signed change to on-hand quantity.
    quantity: int = Field(ge=-100_000, le=100_000)
    reason: Reason


class StockLevelRead(OutputModel):
    product_id: uuid.UUID
    location_id: uuid.UUID
    on_hand: int
    reserved: int
    available: int


class StockRow(OutputModel):
    """Stock for one product, summed over all locations."""

    product_id: uuid.UUID
    sku: str
    name: str
    category_name: str
    on_hand: int
    reserved: int
    available: int
    low_stock_threshold: int
    is_low: bool
    is_out: bool
    locations: list[StockLevelRead]


class MovementRead(OutputModel):
    id: uuid.UUID
    product_id: uuid.UUID
    sku: str
    product_name: str
    location_id: uuid.UUID
    location_name: str
    movement_type: str
    quantity: int
    on_hand_after: int
    reserved_after: int
    reference_type: str | None
    reference_id: uuid.UUID | None
    reason: str | None
    created_by_name: str | None
    created_at: datetime


StockSort = Literal["name", "-name", "available", "-available", "sku"]
StockStatusFilter = Literal["all", "low", "out"]
MovementType = Literal["receipt", "adjustment", "reservation", "release", "issue"]
