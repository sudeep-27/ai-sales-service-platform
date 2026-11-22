"""Catalogue: categories with specification schemas, products, images and price history.

Prices change only through `update_price`, which appends to the price history; quotations
and orders keep the snapshot taken when they were created.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Numeric, Select, case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import service as audit
from app.catalog.models import Category, Product, ProductImage, ProductPrice
from app.catalog.schemas import (
    NULLABLE_PRODUCT_FIELDS,
    CategoryCreate,
    CategoryUpdate,
    ImageIn,
    ProductCreate,
    ProductPriceUpdate,
    ProductUpdate,
)
from app.catalog.specs import (
    SpecField,
    SpecFilter,
    parse_schema,
    parse_spec_filters,
    typed_equals,
    validate_specifications,
)
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.core.search import like_pattern
from app.core.timeutil import utcnow
from app.identity.models import User
from app.identity.principal import Principal
from app.inventory import service as inventory


def _conflict_from(exc: IntegrityError) -> ConflictError:
    text = str(exc.orig)
    if "slug" in text:
        return ConflictError("Another item already uses this slug.", code="SLUG_TAKEN")
    if "sku" in text:
        return ConflictError("Another product already uses this SKU.", code="SKU_TAKEN")
    return ConflictError("The change conflicts with existing data.", code="CONSTRAINT_VIOLATION")


# ------------------------------------------------------------------ categories


async def list_categories(
    session: AsyncSession, organization_id: uuid.UUID, *, include_inactive: bool
) -> list[tuple[Category, int]]:
    async with session.begin():
        counts = (
            select(Product.category_id, func.count().label("n"))
            .where(Product.organization_id == organization_id, Product.archived_at.is_(None))
            .group_by(Product.category_id)
            .subquery()
        )
        query = (
            select(Category, func.coalesce(counts.c.n, 0))
            .outerjoin(counts, counts.c.category_id == Category.id)
            .where(Category.organization_id == organization_id)
            .order_by(Category.sort_order, Category.name)
        )
        if not include_inactive:
            query = query.where(Category.is_active.is_(True))
        return [(category, int(n)) for category, n in (await session.execute(query)).all()]


async def _get_category(
    session: AsyncSession, organization_id: uuid.UUID, category_id: uuid.UUID, *, lock: bool = False
) -> Category:
    query = select(Category).where(
        Category.id == category_id, Category.organization_id == organization_id
    )
    if lock:
        query = query.with_for_update()
    category = (await session.execute(query)).scalar_one_or_none()
    if category is None:
        raise NotFoundError("Category not found.", code="CATEGORY_NOT_FOUND")
    return category


async def create_category(
    session: AsyncSession, principal: Principal, payload: CategoryCreate
) -> Category:
    try:
        async with session.begin():
            category = Category(
                organization_id=principal.organization_id,
                name=payload.name,
                slug=payload.slug,
                description=payload.description,
                spec_schema=[f.model_dump() for f in payload.spec_schema],
                sort_order=payload.sort_order,
            )
            session.add(category)
            await session.flush()
            audit.record(
                session,
                organization_id=principal.organization_id,
                action="category.created",
                entity_type="category",
                entity_id=category.id,
                actor=principal,
                after={"slug": payload.slug},
            )
            await session.refresh(category)
    except IntegrityError as exc:
        raise ConflictError("A category with this slug already exists.", code="SLUG_TAKEN") from exc
    return category


async def update_category(
    session: AsyncSession, principal: Principal, category_id: uuid.UUID, payload: CategoryUpdate
) -> Category:
    async with session.begin():
        category = await _get_category(session, principal.organization_id, category_id, lock=True)
        changes = payload.model_dump(exclude_unset=True)
        if "spec_schema" in changes and payload.spec_schema is not None:
            new_schema = payload.spec_schema
            # Every existing product must still satisfy the new schema; otherwise the
            # change would leave products that can no longer be edited.
            products = (
                await session.execute(
                    select(Product.sku, Product.specifications).where(
                        Product.category_id == category.id, Product.archived_at.is_(None)
                    )
                )
            ).all()
            broken = []
            for sku, specs in products:
                try:
                    validate_specifications(new_schema, specs)
                except BusinessRuleError:
                    broken.append(sku)
            if broken:
                raise ConflictError(
                    f"{len(broken)} product(s) would not match the new attributes "
                    f"(for example {broken[0]}). Update those products first.",
                    code="SCHEMA_IN_USE",
                )
            category.spec_schema = [f.model_dump() for f in new_schema]
        for attr in ("name", "description", "sort_order", "is_active"):
            if attr in changes and (changes[attr] is not None or attr == "description"):
                setattr(category, attr, changes[attr])
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="category.updated",
            entity_type="category",
            entity_id=category.id,
            actor=principal,
            after={k: v for k, v in changes.items() if k != "spec_schema"}
            | (
                {"spec_keys": [f["key"] for f in category.spec_schema]}
                if "spec_schema" in changes
                else {}
            ),
        )
        await session.flush()
        await session.refresh(category)
    return category


# ------------------------------------------------------------------ products


def _image_rows(
    organization_id: uuid.UUID, product_id: uuid.UUID, images: list[ImageIn]
) -> list[ProductImage]:
    return [
        ProductImage(
            organization_id=organization_id,
            product_id=product_id,
            url=image.url,
            alt_text=image.alt_text,
            sort_order=index,
        )
        for index, image in enumerate(images)
    ]


def _check_maintenance(interval: int | None, task: str | None) -> None:
    if (interval is None) != (task is None):
        raise BusinessRuleError(
            "Give both the maintenance interval and the task, or neither.",
            code="MAINTENANCE_INCOMPLETE",
        )


async def create_product(
    session: AsyncSession, principal: Principal, payload: ProductCreate
) -> Product:
    try:
        async with session.begin():
            category = await _get_category(session, principal.organization_id, payload.category_id)
            specs = validate_specifications(
                parse_schema(category.spec_schema), payload.specifications
            )
            data = payload.model_dump(exclude={"images", "specifications"})
            _check_maintenance(payload.maintenance_interval_months, payload.maintenance_task)
            product = Product(
                organization_id=principal.organization_id, specifications=specs, **data
            )
            session.add(product)
            await session.flush()
            session.add_all(_image_rows(principal.organization_id, product.id, payload.images))
            session.add(
                ProductPrice(
                    product_id=product.id,
                    price=product.current_price,
                    tax_rate=product.tax_rate,
                    changed_by=principal.user_id,
                )
            )
            audit.record(
                session,
                organization_id=principal.organization_id,
                action="product.created",
                entity_type="product",
                entity_id=product.id,
                actor=principal,
                after={"sku": product.sku, "price": product.current_price},
            )
            await session.flush()
            await session.refresh(product)
    except IntegrityError as exc:
        raise _conflict_from(exc) from exc
    return product


async def _lock_product(
    session: AsyncSession, organization_id: uuid.UUID, product_id: uuid.UUID
) -> Product:
    product = (
        await session.execute(
            select(Product)
            .where(Product.id == product_id, Product.organization_id == organization_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if product is None:
        raise NotFoundError("Product not found.")
    return product


def _check_version(product: Product, version: int) -> None:
    if product.version != version:
        raise ConflictError(
            "This product was changed by someone else. Reload and try again.",
            code="VERSION_CONFLICT",
        )


async def update_product(
    session: AsyncSession, principal: Principal, product_id: uuid.UUID, payload: ProductUpdate
) -> Product:
    changes = payload.model_dump(exclude_unset=True, exclude={"version", "images"})
    for attr, value in changes.items():
        if value is None and attr not in NULLABLE_PRODUCT_FIELDS:
            raise BusinessRuleError(f"{attr} cannot be empty.", code="FIELD_REQUIRED")
    try:
        async with session.begin():
            product = await _lock_product(session, principal.organization_id, product_id)
            _check_version(product, payload.version)
            category_id = changes.get("category_id", product.category_id)
            if "specifications" in changes or "category_id" in changes:
                category = await _get_category(session, principal.organization_id, category_id)
                changes["specifications"] = validate_specifications(
                    parse_schema(category.spec_schema),
                    changes.get("specifications", product.specifications),
                )
            before = {key: getattr(product, key) for key in changes}
            for key, value in changes.items():
                setattr(product, key, value)
            _check_maintenance(product.maintenance_interval_months, product.maintenance_task)
            if payload.images is not None:
                existing = (
                    await session.execute(
                        select(ProductImage).where(ProductImage.product_id == product.id)
                    )
                ).scalars()
                for image in existing:
                    await session.delete(image)
                await session.flush()
                session.add_all(_image_rows(principal.organization_id, product.id, payload.images))
            product.version += 1
            audit.record(
                session,
                organization_id=principal.organization_id,
                action="product.updated",
                entity_type="product",
                entity_id=product.id,
                actor=principal,
                before=_jsonable(before),
                after=_jsonable(changes)
                | ({"images": len(payload.images)} if payload.images is not None else {}),
            )
            await session.flush()
            await session.refresh(product)
    except IntegrityError as exc:
        raise _conflict_from(exc) from exc
    return product


def _jsonable(values: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in values.items():
        if isinstance(value, uuid.UUID | Decimal | datetime):
            out[key] = str(value)
        else:
            out[key] = value
    return out


async def set_archived(
    session: AsyncSession, principal: Principal, product_id: uuid.UUID, *, archived: bool
) -> Product:
    async with session.begin():
        product = await _lock_product(session, principal.organization_id, product_id)
        if archived == (product.archived_at is not None):
            raise ConflictError(
                "The product is already archived." if archived else "The product is not archived.",
                code="INVALID_STATE",
            )
        product.archived_at = utcnow() if archived else None
        if archived:
            product.is_published = False  # archived products never show in the public catalogue
        product.version += 1
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="product.archived" if archived else "product.restored",
            entity_type="product",
            entity_id=product.id,
            actor=principal,
        )
        await session.flush()
        await session.refresh(product)
    return product


async def update_price(
    session: AsyncSession, principal: Principal, product_id: uuid.UUID, payload: ProductPriceUpdate
) -> Product:
    async with session.begin():
        product = await _lock_product(session, principal.organization_id, product_id)
        _check_version(product, payload.version)
        before = {"price": product.current_price, "tax_rate": product.tax_rate}
        product.current_price = payload.current_price
        product.tax_rate = payload.tax_rate
        product.version += 1
        # Price history is append-only; quotations already sent keep their snapshot prices.
        session.add(
            ProductPrice(
                product_id=product.id,
                price=payload.current_price,
                tax_rate=payload.tax_rate,
                changed_by=principal.user_id,
            )
        )
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="product.price_changed",
            entity_type="product",
            entity_id=product.id,
            actor=principal,
            before=before,
            after={"price": payload.current_price, "tax_rate": payload.tax_rate},
        )
        await session.flush()
        await session.refresh(product)
    return product


# ------------------------------------------------------------------ reading


@dataclass(slots=True)
class ProductView:
    product: Product
    category: Category
    images: list[ProductImage]
    stock: inventory.StockTotals | None


async def get_product(
    session: AsyncSession,
    organization_id: uuid.UUID,
    product_ref: str,
    *,
    include_unpublished: bool,
) -> ProductView:
    """Look up a product by id or slug. The public only sees published, unarchived items."""
    try:
        condition = Product.id == uuid.UUID(product_ref)
    except ValueError:
        condition = Product.slug == product_ref
    async with session.begin():
        query = (
            select(Product, Category)
            .join(Category, Category.id == Product.category_id)
            .where(condition, Product.organization_id == organization_id)
        )
        if not include_unpublished:
            query = query.where(Product.is_published.is_(True), Product.archived_at.is_(None))
        row = (await session.execute(query)).first()
        if row is None:
            raise NotFoundError("Product not found.")
        product, category = row
        images = list(
            (
                await session.execute(
                    select(ProductImage)
                    .where(ProductImage.product_id == product.id)
                    .order_by(ProductImage.sort_order)
                )
            ).scalars()
        )
        totals = (await inventory.stock_totals(session, organization_id, [product.id])).get(
            product.id, inventory.StockTotals(0, 0)
        )
    return ProductView(product, category, images, totals if product.is_stocked else None)


@dataclass(frozen=True, slots=True)
class ProductQuery:
    q: str | None = None
    category_id: uuid.UUID | None = None
    min_price: Decimal | None = None
    max_price: Decimal | None = None
    in_stock: bool | None = None
    installation_required: bool | None = None
    status: str = "published"
    sort: str = "name"
    page: int = 1
    page_size: int = 20
    #: Raw `spec.*` query parameters; parsed against the category's schema.
    raw_spec_filters: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class ProductListRow:
    product: Product
    category_name: str
    image: ProductImage | None
    stock: inventory.StockTotals | None


def _apply_spec_filters(
    query: Select[Any], filters: list[SpecFilter], schema: list[SpecField]
) -> Select[Any]:
    types = {f.key: f.type for f in schema}
    for spec in filters:
        field_type = types[spec.key]
        if spec.equals is not None:
            query = query.where(
                Product.specifications.contains({spec.key: typed_equals(field_type, spec.equals)})
            )
        value = func.jsonb_extract_path(Product.specifications, spec.key)
        # Only numeric JSON values are compared, so a text value can never break the cast.
        number = case(
            (
                func.jsonb_typeof(value) == "number",
                func.jsonb_extract_path_text(Product.specifications, spec.key).cast(Numeric),
            )
        )
        if spec.minimum is not None:
            query = query.where(number >= Decimal(str(spec.minimum)))
        if spec.maximum is not None:
            query = query.where(number <= Decimal(str(spec.maximum)))
    return query


async def list_products(
    session: AsyncSession,
    organization_id: uuid.UUID,
    params: ProductQuery,
    *,
    include_unpublished: bool,
) -> tuple[list[ProductListRow], int]:
    if (
        params.min_price is not None
        and params.max_price is not None
        and params.min_price > params.max_price
    ):
        raise BusinessRuleError("The minimum price is above the maximum.", code="INVALID_FILTER")
    async with session.begin():
        totals = inventory.totals_subquery(organization_id)
        available = func.coalesce(totals.c.available, 0)
        query = (
            select(Product, Category.name, available)
            .join(Category, Category.id == Product.category_id)
            .outerjoin(totals, totals.c.product_id == Product.id)
            .where(Product.organization_id == organization_id)
        )
        status = params.status if include_unpublished else "published"
        if status == "published":
            query = query.where(Product.is_published.is_(True), Product.archived_at.is_(None))
        elif status == "draft":
            query = query.where(Product.is_published.is_(False), Product.archived_at.is_(None))
        elif status == "archived":
            query = query.where(Product.archived_at.is_not(None))
        elif status == "active":
            query = query.where(Product.archived_at.is_(None))

        pattern = like_pattern(params.q or "")
        if pattern:
            query = query.where(
                or_(
                    Product.name.ilike(pattern, escape="\\"),
                    Product.sku.ilike(pattern, escape="\\"),
                    Product.brand.ilike(pattern, escape="\\"),
                )
            )
        if params.category_id:
            query = query.where(Product.category_id == params.category_id)
            if params.raw_spec_filters:
                category = await _get_category(session, organization_id, params.category_id)
                schema = parse_schema(category.spec_schema)
                filters = parse_spec_filters(params.raw_spec_filters, schema)
                query = _apply_spec_filters(query, filters, schema)
        elif params.raw_spec_filters:
            raise BusinessRuleError(
                "Choose a category before filtering by specifications.", code="INVALID_FILTER"
            )
        if params.min_price is not None:
            query = query.where(Product.current_price >= params.min_price)
        if params.max_price is not None:
            query = query.where(Product.current_price <= params.max_price)
        if params.installation_required is not None:
            query = query.where(Product.installation_required.is_(params.installation_required))
        if params.in_stock is True:
            # Services and other non-stocked items are always available.
            query = query.where(or_(Product.is_stocked.is_(False), available > 0))
        elif params.in_stock is False:
            query = query.where(Product.is_stocked.is_(True), available <= 0)

        total = (
            await session.execute(select(func.count()).select_from(query.subquery()))
        ).scalar_one()
        orderings: dict[str, list[Any]] = {
            "name": [Product.name.asc()],
            "-name": [Product.name.desc()],
            "price": [Product.current_price.asc(), Product.name.asc()],
            "-price": [Product.current_price.desc(), Product.name.asc()],
            "newest": [Product.created_at.desc()],
            "oldest": [Product.created_at.asc()],
        }
        order = orderings[params.sort]
        rows = (
            await session.execute(
                query.order_by(*order, Product.id)
                .offset((params.page - 1) * params.page_size)
                .limit(params.page_size)
            )
        ).all()
        product_ids = [product.id for product, _, _ in rows]
        first_images: dict[uuid.UUID, ProductImage] = {}
        if product_ids:
            for image in (
                await session.execute(
                    select(ProductImage)
                    .where(ProductImage.product_id.in_(product_ids))
                    .order_by(ProductImage.product_id, ProductImage.sort_order)
                )
            ).scalars():
                first_images.setdefault(image.product_id, image)
        stock = await inventory.stock_totals(session, organization_id, product_ids)
    result = [
        ProductListRow(
            product=product,
            category_name=category_name,
            image=first_images.get(product.id),
            stock=stock.get(product.id, inventory.StockTotals(0, 0))
            if product.is_stocked
            else None,
        )
        for product, category_name, _ in rows
    ]
    return result, int(total)


@dataclass(frozen=True, slots=True)
class PriceHistoryRow:
    price: Decimal
    tax_rate: Decimal
    effective_from: datetime
    changed_by_name: str | None


async def price_history(
    session: AsyncSession, organization_id: uuid.UUID, product_id: uuid.UUID
) -> list[PriceHistoryRow]:
    async with session.begin():
        exists = (
            await session.execute(
                select(Product.id).where(
                    Product.id == product_id, Product.organization_id == organization_id
                )
            )
        ).first()
        if exists is None:
            raise NotFoundError("Product not found.")
        rows = (
            await session.execute(
                select(ProductPrice, User.full_name)
                .outerjoin(User, User.id == ProductPrice.changed_by)
                .where(ProductPrice.product_id == product_id)
                .order_by(ProductPrice.effective_from.desc(), ProductPrice.id.desc())
            )
        ).all()
    return [PriceHistoryRow(p.price, p.tax_rate, p.effective_from, name) for p, name in rows]


# ------------------------------------------------------------------ product facts (assistant)


@dataclass(frozen=True, slots=True)
class SpecValue:
    key: str
    label: str
    unit: str | None
    value: Any


@dataclass(frozen=True, slots=True)
class ProductFacts:
    """A published product as verified facts: catalogue fields, labelled specifications
    and current stock. What the assistant may say about a product comes from here."""

    id: uuid.UUID
    sku: str
    name: str
    slug: str
    brand: str | None
    model: str | None
    category_slug: str
    category_name: str
    description: str | None
    price: Decimal
    tax_rate: Decimal
    installation_required: bool
    installation_charge: Decimal
    warranty_months: int
    maintenance_interval_months: int | None
    maintenance_task: str | None
    specs: tuple[SpecValue, ...]
    is_stocked: bool
    available: int | None
    low_stock_threshold: int

    @property
    def availability(self) -> str:
        """in_stock, low_stock, out_of_stock, or available (not a stocked item)."""
        if not self.is_stocked or self.available is None:
            return "available"
        if self.available <= 0:
            return "out_of_stock"
        if self.available <= self.low_stock_threshold:
            return "low_stock"
        return "in_stock"


def _labelled_specs(category: Category, values: dict[str, Any]) -> tuple[SpecValue, ...]:
    try:
        schema = parse_schema(category.spec_schema)
    except ValueError:
        schema = []
    known = {f.key: f for f in schema}
    out = [
        SpecValue(key=f.key, label=f.label, unit=f.unit, value=values[f.key])
        for f in schema
        if values.get(f.key) not in (None, "")
    ]
    out.extend(
        SpecValue(key=k, label=k.replace("_", " ").capitalize(), unit=None, value=v)
        for k, v in sorted(values.items())
        if k not in known and v not in (None, "") and not isinstance(v, dict | list)
    )
    return tuple(out)


def _facts(
    product: Product, category: Category, totals: inventory.StockTotals | None
) -> ProductFacts:
    return ProductFacts(
        id=product.id,
        sku=product.sku,
        name=product.name,
        slug=product.slug,
        brand=product.brand,
        model=product.model,
        category_slug=category.slug,
        category_name=category.name,
        description=product.description,
        price=product.current_price,
        tax_rate=product.tax_rate,
        installation_required=product.installation_required,
        installation_charge=product.installation_charge,
        warranty_months=product.warranty_months,
        maintenance_interval_months=product.maintenance_interval_months,
        maintenance_task=product.maintenance_task,
        specs=_labelled_specs(category, product.specifications or {}),
        is_stocked=product.is_stocked,
        available=totals.available if product.is_stocked and totals else None,
        low_stock_threshold=product.low_stock_threshold,
    )


def _published(organization_id: uuid.UUID) -> Select[tuple[Product, Category]]:
    return (
        select(Product, Category)
        .join(Category, Category.id == Product.category_id)
        .where(
            Product.organization_id == organization_id,
            Product.is_published.is_(True),
            Product.archived_at.is_(None),
        )
    )


async def _with_stock(
    session: AsyncSession, organization_id: uuid.UUID, rows: list[tuple[Product, Category]]
) -> list[ProductFacts]:
    stock = await inventory.stock_totals(session, organization_id, [p.id for p, _ in rows])
    return [
        _facts(product, category, stock.get(product.id, inventory.StockTotals(0, 0)))
        for product, category in rows
    ]


async def product_facts(
    session: AsyncSession, organization_id: uuid.UUID, refs: list[str]
) -> list[ProductFacts]:
    """Published products by id or SKU (case-insensitive), in the order asked; unknown or
    unpublished references are left out."""
    async with session.begin():
        return await product_facts_in_tx(session, organization_id, refs)


async def product_facts_in_tx(
    session: AsyncSession, organization_id: uuid.UUID, refs: list[str]
) -> list[ProductFacts]:
    """`product_facts` inside the caller's transaction."""
    ids: list[uuid.UUID] = []
    skus: list[str] = []
    for ref in refs:
        try:
            ids.append(uuid.UUID(ref))
        except ValueError:
            skus.append(ref.strip().upper())
    if not ids and not skus:
        return []
    query = _published(organization_id).where(
        or_(Product.id.in_(ids), func.upper(Product.sku).in_(skus))
    )
    rows = [(p, c) for p, c in (await session.execute(query)).all()]
    facts = await _with_stock(session, organization_id, rows)
    by_ref: dict[str, ProductFacts] = {}
    for item in facts:
        by_ref[str(item.id)] = item
        by_ref[item.sku.upper()] = item
    ordered: list[ProductFacts] = []
    for ref in refs:
        found = by_ref.get(ref) or by_ref.get(ref.strip().upper())
        if found is not None and found not in ordered:
            ordered.append(found)
    return ordered


async def search_published(
    session: AsyncSession,
    organization_id: uuid.UUID,
    words: list[str],
    *,
    category_slug: str | None = None,
    max_price: Decimal | None = None,
    in_stock_only: bool = False,
    limit: int = 5,
) -> list[ProductFacts]:
    """Published products matching any of the words, best first (name and SKU matches
    count most, then brand and category, then the description). With no matching words,
    the category's products by price."""
    async with session.begin():
        totals = inventory.totals_subquery(organization_id)
        available = func.coalesce(totals.c.available, 0)
        base = _published(organization_id).outerjoin(totals, totals.c.product_id == Product.id)
        if category_slug:
            base = base.where(Category.slug == category_slug)
        if max_price is not None:
            base = base.where(Product.current_price <= max_price)
        if in_stock_only:
            base = base.where(or_(Product.is_stocked.is_(False), available > 0))
        score: Any = None
        for word in words[:8]:
            pattern = like_pattern(word)
            if not pattern:
                continue
            term = (
                case((Product.name.ilike(pattern, escape="\\"), 3), else_=0)
                + case((Product.sku.ilike(pattern, escape="\\"), 3), else_=0)
                + case((func.coalesce(Product.brand, "").ilike(pattern, escape="\\"), 2), else_=0)
                + case((Category.name.ilike(pattern, escape="\\"), 2), else_=0)
                + case(
                    (func.coalesce(Product.description, "").ilike(pattern, escape="\\"), 1),
                    else_=0,
                )
            )
            score = term if score is None else score + term
        rows: list[tuple[Product, Category]] = []
        if score is not None:
            ranked = base.add_columns(score.label("score")).where(score > 0)
            result = await session.execute(
                ranked.order_by(score.desc(), Product.current_price, Product.sku).limit(limit)
            )
            rows = [(r[0], r[1]) for r in result.all()]
        if not rows and category_slug:
            result = await session.execute(
                base.order_by(Product.current_price, Product.sku).limit(limit)
            )
            rows = [(r[0], r[1]) for r in result.all()]
        return await _with_stock(session, organization_id, rows)


async def category_slug_of_product(
    session: AsyncSession, organization_id: uuid.UUID, product_id: uuid.UUID
) -> str | None:
    """The category slug of any product (published or not), in the caller's transaction."""
    slug: str | None = (
        await session.execute(
            select(Category.slug)
            .join(Product, Product.category_id == Category.id)
            .where(Product.id == product_id, Product.organization_id == organization_id)
        )
    ).scalar_one_or_none()
    return slug
