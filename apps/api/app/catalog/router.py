from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, status

from app.api.deps import SessionDep, SettingsDep
from app.catalog import service
from app.catalog.models import Category
from app.catalog.schemas import (
    CategoryCreate,
    CategoryRead,
    CategoryUpdate,
    ImageRead,
    PricePoint,
    ProductCreate,
    ProductDetail,
    ProductListItem,
    ProductPriceUpdate,
    ProductRead,
    ProductSort,
    ProductStatusFilter,
    ProductUpdate,
    StockSummary,
)
from app.catalog.specs import SpecFieldRead, parse_schema
from app.core.schemas import OffsetPage
from app.identity.dependencies import OptionalPrincipalDep, require
from app.identity.principal import Principal
from app.inventory.service import is_low
from app.tenancy.service import default_organization_id

router = APIRouter(prefix="/catalog", tags=["catalog"])
CatalogManager = Annotated[Principal, Depends(require("catalog:manage"))]


async def _scope(
    session: SessionDep, settings: SettingsDep, principal: Principal | None
) -> tuple[uuid.UUID, bool, bool]:
    """(organisation, may see unpublished items, may see stock figures)."""
    if principal is not None:
        return (
            principal.organization_id,
            principal.can("catalog:manage"),
            principal.can("inventory:read"),
        )
    return await default_organization_id(session, settings), False, False


def _category_read(category: Category, product_count: int = 0) -> CategoryRead:
    return CategoryRead(
        id=category.id,
        name=category.name,
        slug=category.slug,
        description=category.description,
        spec_schema=[SpecFieldRead(**f.model_dump()) for f in parse_schema(category.spec_schema)],
        is_active=category.is_active,
        sort_order=category.sort_order,
        product_count=product_count,
    )


# ------------------------------------------------------------------ categories


@router.get("/categories", response_model=list[CategoryRead])
async def list_categories(
    session: SessionDep,
    settings: SettingsDep,
    principal: OptionalPrincipalDep,
    include_inactive: bool = False,
) -> list[CategoryRead]:
    """Public. Catalogue managers may include inactive categories."""
    org_id, is_manager, _ = await _scope(session, settings, principal)
    rows = await service.list_categories(
        session, org_id, include_inactive=include_inactive and is_manager
    )
    return [_category_read(category, count) for category, count in rows]


@router.post("/categories", response_model=CategoryRead, status_code=status.HTTP_201_CREATED)
async def create_category(
    payload: CategoryCreate, principal: CatalogManager, session: SessionDep
) -> CategoryRead:
    return _category_read(await service.create_category(session, principal, payload))


@router.patch("/categories/{category_id}", response_model=CategoryRead)
async def update_category(
    category_id: uuid.UUID, payload: CategoryUpdate, principal: CatalogManager, session: SessionDep
) -> CategoryRead:
    return _category_read(await service.update_category(session, principal, category_id, payload))


# ------------------------------------------------------------------ products


@router.get("/products", response_model=OffsetPage[ProductListItem])
async def list_products(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    principal: OptionalPrincipalDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    category_id: uuid.UUID | None = None,
    min_price: Annotated[Decimal | None, Query(ge=0, max_digits=12, decimal_places=2)] = None,
    max_price: Annotated[Decimal | None, Query(ge=0, max_digits=12, decimal_places=2)] = None,
    in_stock: bool | None = None,
    installation_required: bool | None = None,
    product_status: Annotated[ProductStatusFilter, Query(alias="status")] = "published",
    sort: ProductSort = "name",
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> OffsetPage[ProductListItem]:
    """Public catalogue search. Filter by specification with `spec.<key>=value` (text,
    choice, yes/no) or `spec.<key>.min` / `spec.<key>.max` (numbers) once a category is
    chosen. Catalogue managers may also list drafts and archived products via `status`."""
    org_id, is_manager, sees_stock = await _scope(session, settings, principal)
    raw_specs = {k: v for k, v in request.query_params.items() if k.startswith("spec.")}
    params = service.ProductQuery(
        q=q,
        category_id=category_id,
        min_price=min_price,
        max_price=max_price,
        in_stock=in_stock,
        installation_required=installation_required,
        status=product_status,
        sort=sort,
        page=page,
        page_size=page_size,
        raw_spec_filters=raw_specs,
    )
    rows, total = await service.list_products(
        session, org_id, params, include_unpublished=is_manager
    )
    items = []
    for row in rows:
        p = row.product
        items.append(
            ProductListItem(
                id=p.id,
                sku=p.sku,
                name=p.name,
                slug=p.slug,
                brand=p.brand,
                category_id=p.category_id,
                category_name=row.category_name,
                current_price=p.current_price,
                tax_rate=p.tax_rate,
                warranty_months=p.warranty_months,
                installation_required=p.installation_required,
                is_published=p.is_published,
                archived_at=p.archived_at,
                image=ImageRead.model_validate(row.image) if row.image else None,
                in_stock=None if row.stock is None else row.stock.available > 0,
                available=row.stock.available if sees_stock and row.stock else None,
                is_low_stock=(
                    is_low(row.stock.available, p.low_stock_threshold)
                    if sees_stock and row.stock
                    else None
                ),
            )
        )
    return OffsetPage[ProductListItem](items=items, total=total, page=page, page_size=page_size)


@router.get("/products/{product_ref}", response_model=ProductDetail)
async def get_product(
    product_ref: Annotated[str, Path(min_length=1, max_length=80)],
    session: SessionDep,
    settings: SettingsDep,
    principal: OptionalPrincipalDep,
) -> ProductDetail:
    """Public: a published product by id or slug. Managers also see drafts and archived."""
    org_id, is_manager, sees_stock = await _scope(session, settings, principal)
    view = await service.get_product(session, org_id, product_ref, include_unpublished=is_manager)
    stock = None
    if sees_stock and view.stock is not None:
        stock = StockSummary(
            on_hand=view.stock.on_hand,
            reserved=view.stock.reserved,
            available=view.stock.available,
            is_low=is_low(view.stock.available, view.product.low_stock_threshold),
        )
    base = ProductRead.model_validate(view.product).model_dump()
    return ProductDetail(
        **base,
        category=_category_read(view.category),
        images=[ImageRead.model_validate(i) for i in view.images],
        in_stock=None if view.stock is None else view.stock.available > 0,
        stock=stock,
    )


@router.post("/products", response_model=ProductRead, status_code=status.HTTP_201_CREATED)
async def create_product(
    payload: ProductCreate, principal: CatalogManager, session: SessionDep
) -> ProductRead:
    return ProductRead.model_validate(await service.create_product(session, principal, payload))


@router.patch("/products/{product_id}", response_model=ProductRead)
async def update_product(
    product_id: uuid.UUID, payload: ProductUpdate, principal: CatalogManager, session: SessionDep
) -> ProductRead:
    return ProductRead.model_validate(
        await service.update_product(session, principal, product_id, payload)
    )


@router.patch("/products/{product_id}/price", response_model=ProductRead)
async def update_price(
    product_id: uuid.UUID,
    payload: ProductPriceUpdate,
    principal: CatalogManager,
    session: SessionDep,
) -> ProductRead:
    return ProductRead.model_validate(
        await service.update_price(session, principal, product_id, payload)
    )


@router.post("/products/{product_id}/archive", response_model=ProductRead)
async def archive_product(
    product_id: uuid.UUID, principal: CatalogManager, session: SessionDep
) -> ProductRead:
    return ProductRead.model_validate(
        await service.set_archived(session, principal, product_id, archived=True)
    )


@router.post("/products/{product_id}/restore", response_model=ProductRead)
async def restore_product(
    product_id: uuid.UUID, principal: CatalogManager, session: SessionDep
) -> ProductRead:
    return ProductRead.model_validate(
        await service.set_archived(session, principal, product_id, archived=False)
    )


@router.get("/products/{product_id}/price-history", response_model=list[PricePoint])
async def price_history(
    product_id: uuid.UUID, principal: CatalogManager, session: SessionDep
) -> list[PricePoint]:
    rows = await service.price_history(session, principal.organization_id, product_id)
    return [
        PricePoint(
            price=r.price,
            tax_rate=r.tax_rate,
            effective_from=r.effective_from,
            changed_by_name=r.changed_by_name,
        )
        for r in rows
    ]
