from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints, field_validator

from app.catalog.specs import MAX_FIELDS, SpecField, SpecFieldRead, check_unique_keys
from app.core.money import Money
from app.core.schemas import InputModel, OutputModel

Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=80)]
Sku = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9-]{1,39}$")]
TaxRate = Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)]
NonNegativeMoney = Annotated[Money, Field(ge=0)]
ProductName = Annotated[str, StringConstraints(min_length=2, max_length=160)]
ShortText = Annotated[str, StringConstraints(max_length=80)]
LongText = Annotated[str, StringConstraints(max_length=5000)]
Notes = Annotated[str, StringConstraints(max_length=2000)]
MaintenanceTask = Annotated[str, StringConstraints(min_length=3, max_length=120)]
MaintenanceInterval = Annotated[int, Field(ge=1, le=120)]
UnitOfMeasure = Literal["unit", "set", "metre"]
MAX_IMAGES = 8


# ------------------------------------------------------------------ categories


class CategoryCreate(InputModel):
    name: Annotated[str, StringConstraints(min_length=2, max_length=80)]
    slug: Slug
    description: Annotated[str, StringConstraints(max_length=500)] | None = None
    spec_schema: list[SpecField] = Field(default_factory=list, max_length=MAX_FIELDS)
    sort_order: int = Field(default=0, ge=0, le=1000)

    @field_validator("spec_schema")
    @classmethod
    def _unique_keys(cls, value: list[SpecField]) -> list[SpecField]:
        return check_unique_keys(value)


class CategoryUpdate(InputModel):
    name: Annotated[str, StringConstraints(min_length=2, max_length=80)] | None = None
    description: Annotated[str, StringConstraints(max_length=500)] | None = None
    spec_schema: list[SpecField] | None = Field(default=None, max_length=MAX_FIELDS)
    sort_order: int | None = Field(default=None, ge=0, le=1000)
    is_active: bool | None = None

    @field_validator("spec_schema")
    @classmethod
    def _unique_keys(cls, value: list[SpecField] | None) -> list[SpecField] | None:
        return None if value is None else check_unique_keys(value)


class CategoryRead(OutputModel):
    id: uuid.UUID
    name: str
    slug: str
    description: str | None
    spec_schema: list[SpecFieldRead]
    is_active: bool
    sort_order: int
    product_count: int = 0


# ------------------------------------------------------------------ products


class ImageIn(InputModel):
    url: Annotated[str, StringConstraints(pattern=r"^https://\S+$", max_length=2000)]
    alt_text: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class ImageRead(OutputModel):
    id: uuid.UUID
    url: str
    alt_text: str
    sort_order: int


class ProductCreate(InputModel):
    category_id: uuid.UUID
    sku: Sku
    name: ProductName
    slug: Slug
    brand: ShortText | None = None
    model: ShortText | None = None
    description: LongText | None = None
    specifications: dict[str, Any] = Field(default_factory=dict)
    unit_of_measure: UnitOfMeasure = "unit"
    current_price: NonNegativeMoney
    tax_rate: TaxRate
    warranty_months: int = Field(default=0, ge=0, le=600)
    installation_required: bool = False
    installation_notes: Notes | None = None
    installation_charge: NonNegativeMoney = Decimal("0")
    low_stock_threshold: int = Field(default=0, ge=0, le=100_000)
    #: Routine maintenance after installation; set both or neither.
    maintenance_interval_months: MaintenanceInterval | None = None
    maintenance_task: MaintenanceTask | None = None
    is_stocked: bool = True
    is_published: bool = False
    images: list[ImageIn] = Field(default_factory=list, max_length=MAX_IMAGES)


class ProductUpdate(InputModel):
    """Partial update of descriptive fields. Price and tax change through
    `PATCH /catalog/products/{id}/price` so every change is recorded in the price history."""

    #: Optimistic lock: the version the editor last saw.
    version: int = Field(ge=1)
    category_id: uuid.UUID | None = None
    name: ProductName | None = None
    slug: Slug | None = None
    brand: ShortText | None = None
    model: ShortText | None = None
    description: LongText | None = None
    specifications: dict[str, Any] | None = None
    unit_of_measure: UnitOfMeasure | None = None
    warranty_months: int | None = Field(default=None, ge=0, le=600)
    installation_required: bool | None = None
    installation_notes: Notes | None = None
    installation_charge: NonNegativeMoney | None = None
    low_stock_threshold: int | None = Field(default=None, ge=0, le=100_000)
    maintenance_interval_months: MaintenanceInterval | None = None
    maintenance_task: MaintenanceTask | None = None
    is_stocked: bool | None = None
    is_published: bool | None = None
    images: list[ImageIn] | None = Field(default=None, max_length=MAX_IMAGES)


#: Fields of ProductUpdate that may be explicitly cleared with null.
NULLABLE_PRODUCT_FIELDS = frozenset(
    {
        "brand",
        "model",
        "description",
        "installation_notes",
        "maintenance_interval_months",
        "maintenance_task",
    }
)


class ProductPriceUpdate(InputModel):
    current_price: NonNegativeMoney
    tax_rate: TaxRate
    #: Optimistic lock: the version the editor last saw.
    version: int = Field(ge=1)


class ProductRead(OutputModel):
    id: uuid.UUID
    category_id: uuid.UUID
    sku: str
    name: str
    slug: str
    brand: str | None
    model: str | None
    description: str | None
    specifications: dict[str, Any]
    unit_of_measure: str
    current_price: Money
    tax_rate: Decimal
    warranty_months: int
    installation_required: bool
    installation_notes: str | None
    installation_charge: Money
    low_stock_threshold: int
    maintenance_interval_months: int | None
    maintenance_task: str | None
    is_stocked: bool
    is_published: bool
    archived_at: datetime | None
    version: int
    created_at: datetime
    updated_at: datetime


class StockSummary(OutputModel):
    on_hand: int
    reserved: int
    available: int
    is_low: bool


class ProductDetail(ProductRead):
    category: CategoryRead
    images: list[ImageRead]
    in_stock: bool | None
    #: Only for users who may read inventory.
    stock: StockSummary | None = None


class ProductListItem(OutputModel):
    id: uuid.UUID
    sku: str
    name: str
    slug: str
    brand: str | None
    category_id: uuid.UUID
    category_name: str
    current_price: Money
    tax_rate: Decimal
    warranty_months: int
    installation_required: bool
    is_published: bool
    archived_at: datetime | None
    image: ImageRead | None
    in_stock: bool | None
    #: Only for users who may read inventory.
    available: int | None = None
    is_low_stock: bool | None = None


class PricePoint(OutputModel):
    price: Money
    tax_rate: Decimal
    effective_from: datetime
    changed_by_name: str | None


ProductSort = Literal["name", "-name", "price", "-price", "newest", "oldest"]
ProductStatusFilter = Literal["published", "draft", "archived", "active", "all"]
