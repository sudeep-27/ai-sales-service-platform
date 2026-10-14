"""Shared Pydantic building blocks for request/response schemas."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class InputModel(BaseModel):
    """Base for request bodies: unknown fields are rejected, strings are trimmed."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class OutputModel(BaseModel):
    """Base for response bodies; can be built from ORM objects."""

    model_config = ConfigDict(from_attributes=True)


class CursorPage[T](OutputModel):
    """Cursor-paginated list response: `{items, next_cursor}`."""

    items: list[T]
    next_cursor: str | None = Field(
        default=None, description="Opaque cursor for the next page; null when there are no more."
    )


class OffsetPage[T](OutputModel):
    """Offset-paginated list response for admin tables that need page numbers."""

    items: list[T]
    total: int
    page: int
    page_size: int
