"""Shared column helpers for ORM models (keeps types identical to the SQL migrations)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from sqlalchemy import DateTime, Integer, Numeric, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.ids import uuid7
from app.core.timeutil import utcnow

UUIDPk = Annotated[uuid.UUID, mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)]
Money = Annotated[Decimal, mapped_column(Numeric(12, 2, asdecimal=True))]
Percent = Annotated[Decimal, mapped_column(Numeric(5, 2, asdecimal=True))]
Quantity = Annotated[Decimal, mapped_column(Numeric(12, 3, asdecimal=True))]


class CreatedAtMixin:
    # Set by the application clock (app.core.timeutil); the server default covers raw SQL.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now(), nullable=False
    )


class TimestampsMixin(CreatedAtMixin):
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
        nullable=False,
    )


class VersionMixin:
    """Optimistic-locking counter; services bump it on every change."""

    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1", default=1)
