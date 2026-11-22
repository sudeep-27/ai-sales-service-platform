"""Stored recommendation runs and their items (migration 0009).

A run keeps the answers, the derived needs and the engine and ruleset versions, so any
recommendation can be explained and reproduced later. Database triggers keep runs and
items unchanged after creation (a run can only gain a lead and a quote-request time).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.model_types import CreatedAtMixin, Money, UUIDPk


def _fk(column: str, target: str, table: str, ondelete: str = "RESTRICT") -> ForeignKey:
    return ForeignKey(target, ondelete=ondelete, name=f"fk_{table}_{column}_{target.split('.')[0]}")


class RecommendationRun(CreatedAtMixin, Base):
    __tablename__ = "recommendation_runs"
    __table_args__ = (
        Index("ix_recommendation_runs_organization_id_created_at", "organization_id", "created_at"),
        Index("ix_recommendation_runs_customer_id", "customer_id"),
        Index("ix_recommendation_runs_lead_id", "lead_id"),
    )

    id: Mapped[UUIDPk]
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("organization_id", "organizations.id", "recommendation_runs")
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("category_id", "categories.id", "recommendation_runs")
    )
    category_slug: Mapped[str] = mapped_column(Text)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("customer_id", "customers.id", "recommendation_runs")
    )
    lead_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("lead_id", "leads.id", "recommendation_runs")
    )
    inputs: Mapped[dict[str, Any]] = mapped_column(JSONB)
    derived: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    assumptions: Mapped[list[str]] = mapped_column(JSONB, server_default="[]", default=list)
    engine_version: Mapped[str] = mapped_column(Text)
    ruleset_version: Mapped[str] = mapped_column(Text)
    eligible_count: Mapped[int] = mapped_column(Integer)
    top_product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("top_product_id", "products.id", "recommendation_runs")
    )
    quote_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: The factor weights this run used, and whether they were the default or the
    #: organisation's own (Prompt 6).
    scoring_weights: Mapped[dict[str, float]] = mapped_column(
        JSONB, server_default="{}", default=dict
    )
    config_source: Mapped[str] = mapped_column(Text, server_default="default", default="default")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), _fk("created_by", "users.id", "recommendation_runs", "SET NULL")
    )


class RecommendationItem(Base):
    """A product in a run: ranked with its score breakdown, or excluded with the reasons."""

    __tablename__ = "recommendation_items"
    __table_args__ = (
        UniqueConstraint("run_id", "product_id", name="uq_recommendation_items_run_id_product_id"),
        Index(
            "uq_recommendation_items_run_id_rank",
            "run_id",
            "rank",
            unique=True,
            postgresql_where=text("NOT is_excluded"),
        ),
    )

    id: Mapped[UUIDPk]
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("run_id", "recommendation_runs.id", "recommendation_items")
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), _fk("product_id", "products.id", "recommendation_items")
    )
    sku_snapshot: Mapped[str] = mapped_column(Text)
    name_snapshot: Mapped[str] = mapped_column(Text)
    price_at_run: Mapped[Money]
    is_excluded: Mapped[bool] = mapped_column(Boolean)
    rank: Mapped[int | None] = mapped_column(Integer)
    total_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 3, asdecimal=True))
    headline: Mapped[str | None] = mapped_column(Text)
    score_breakdown: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default="[]", default=list
    )
    warnings: Mapped[list[str]] = mapped_column(JSONB, server_default="[]", default=list)
    exclusion_reasons: Mapped[list[str]] = mapped_column(JSONB, server_default="[]", default=list)
    installation_charge: Mapped[Money] = mapped_column(server_default="0", default=Decimal("0"))
    #: in_stock | made_to_order | out_of_stock when the run was made (None for older runs).
    availability: Mapped[str | None] = mapped_column(Text)
    available_units: Mapped[int | None] = mapped_column(Integer)
    attributes: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, server_default="[]", default=list
    )
