from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.model_types import Money, Percent, TimestampsMixin, UUIDPk, VersionMixin


class Category(TimestampsMixin, Base):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("organization_id", "slug", name="uq_categories_organization_id_slug"),
        CheckConstraint(
            "jsonb_typeof(spec_schema) = 'array'", name="ck_categories_spec_schema_is_array"
        ),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "organizations.id",
            ondelete="RESTRICT",
            name="fk_categories_organization_id_organizations",
        ),
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("categories.id", ondelete="RESTRICT", name="fk_categories_parent_id_categories"),
    )
    name: Mapped[str] = mapped_column(Text)
    slug: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    #: List of attribute definitions (see app.catalog.specs.SpecField).
    spec_schema: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default="[]", default=list
    )
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true", default=True)
    sort_order: Mapped[int] = mapped_column(Integer, server_default="0", default=0)


class Product(TimestampsMixin, VersionMixin, Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("organization_id", "sku", name="uq_products_organization_id_sku"),
        UniqueConstraint("organization_id", "slug", name="uq_products_organization_id_slug"),
        Index(
            "ix_products_organization_id_category_id",
            "organization_id",
            "category_id",
            "is_published",
        ),
        Index(
            "ix_products_name_trgm",
            "name",
            postgresql_using="gin",
            postgresql_ops={"name": "gin_trgm_ops"},
        ),
        Index(
            "ix_products_sku_trgm",
            "sku",
            postgresql_using="gin",
            postgresql_ops={"sku": "gin_trgm_ops"},
        ),
        Index(
            "ix_products_specifications",
            "specifications",
            postgresql_using="gin",
            postgresql_ops={"specifications": "jsonb_path_ops"},
        ),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "organizations.id",
            ondelete="RESTRICT",
            name="fk_products_organization_id_organizations",
        ),
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("categories.id", ondelete="RESTRICT", name="fk_products_category_id_categories"),
    )
    sku: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    slug: Mapped[str] = mapped_column(Text)
    brand: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    specifications: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}", default=dict)
    unit_of_measure: Mapped[str] = mapped_column(Text, server_default="unit", default="unit")
    is_stocked: Mapped[bool] = mapped_column(Boolean, server_default="true", default=True)
    is_published: Mapped[bool] = mapped_column(Boolean, server_default="false", default=False)
    current_price: Mapped[Money]
    tax_rate: Mapped[Percent]
    warranty_months: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    installation_required: Mapped[bool] = mapped_column(
        Boolean, server_default="false", default=False
    )
    installation_notes: Mapped[str | None] = mapped_column(Text)
    installation_charge: Mapped[Money] = mapped_column(server_default="0", default=Decimal("0"))
    low_stock_threshold: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    #: Routine maintenance after installation (e.g. purifier filter change every 6 months).
    maintenance_interval_months: Mapped[int | None] = mapped_column(Integer)
    maintenance_task: Mapped[str | None] = mapped_column(Text)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProductPrice(Base):
    """Append-only price history (enforced by trigger)."""

    __tablename__ = "product_prices"
    __table_args__ = (
        Index("ix_product_prices_product_id_effective_from", "product_id", "effective_from"),
    )

    id: Mapped[UUIDPk]
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "products.id", ondelete="RESTRICT", name="fk_product_prices_product_id_products"
        ),
    )
    price: Mapped[Money]
    tax_rate: Mapped[Percent]
    effective_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    changed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL", name="fk_product_prices_changed_by_users"),
    )


class ProductImage(Base):
    __tablename__ = "product_images"
    __table_args__ = (Index("ix_product_images_product_id", "product_id", "sort_order"),)

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "organizations.id",
            ondelete="RESTRICT",
            name="fk_product_images_organization_id_organizations",
        ),
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE", name="fk_product_images_product_id_products"),
    )
    url: Mapped[str] = mapped_column(Text)
    alt_text: Mapped[str] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
