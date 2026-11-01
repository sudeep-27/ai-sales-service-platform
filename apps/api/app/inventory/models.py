from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.model_types import CreatedAtMixin, TimestampsMixin, UUIDPk
from app.core.timeutil import utcnow


def _fk(column: str, target: str, table: str, ondelete: str = "RESTRICT") -> ForeignKey:
    ref_table = target.split(".")[0]
    return ForeignKey(target, ondelete=ondelete, name=f"fk_{table}_{column}_{ref_table}")


class StockLocation(CreatedAtMixin, Base):
    __tablename__ = "stock_locations"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_stock_locations_organization_id_name"),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("organization_id", "organizations.id", "stock_locations")
    )
    name: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(Text, server_default="warehouse", default="warehouse")


class StockLevel(Base):
    """Current quantity per product and location. Changed only by the inventory service
    under a row lock, always together with a StockMovement row."""

    __tablename__ = "stock_levels"
    __table_args__ = (
        UniqueConstraint(
            "product_id", "location_id", name="uq_stock_levels_product_id_location_id"
        ),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("organization_id", "organizations.id", "stock_levels")
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("product_id", "products.id", "stock_levels")
    )
    location_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("location_id", "stock_locations.id", "stock_levels")
    )
    on_hand: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    reserved: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )

    @property
    def available(self) -> int:
        return self.on_hand - self.reserved


class StockMovement(CreatedAtMixin, Base):
    """Immutable ledger row (enforced by trigger)."""

    __tablename__ = "stock_movements"
    __table_args__ = (
        Index(
            "ix_stock_movements_organization_id_product_id",
            "organization_id",
            "product_id",
            "created_at",
        ),
        Index("ix_stock_movements_reference", "reference_type", "reference_id"),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("organization_id", "organizations.id", "stock_movements")
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("product_id", "products.id", "stock_movements")
    )
    location_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("location_id", "stock_locations.id", "stock_movements")
    )
    movement_type: Mapped[str] = mapped_column(Text)
    quantity: Mapped[int] = mapped_column(Integer)
    on_hand_after: Mapped[int] = mapped_column(Integer)
    reserved_after: Mapped[int] = mapped_column(Integer)
    reference_type: Mapped[str | None] = mapped_column(Text)
    reference_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("created_by", "users.id", "stock_movements", "SET NULL")
    )


class StockReservation(TimestampsMixin, Base):
    __tablename__ = "stock_reservations"
    __table_args__ = (Index("ix_stock_reservations_order_item_id", "order_item_id"),)

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("organization_id", "organizations.id", "stock_reservations")
    )
    order_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("order_item_id", "order_items.id", "stock_reservations")
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("product_id", "products.id", "stock_reservations")
    )
    location_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("location_id", "stock_locations.id", "stock_reservations")
    )
    quantity: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text, server_default="active", default="active")
