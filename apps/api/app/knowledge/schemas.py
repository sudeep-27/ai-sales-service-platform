"""Knowledge base API shapes (docs/API_SPECIFICATION.md, Knowledge)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import Field

from app.core.schemas import InputModel, OutputModel


class DocumentRead(OutputModel):
    id: uuid.UUID
    slug: str
    title: str
    doc_type: str
    category: str
    audience: str
    version: str
    status: str = Field(description="approved, draft or withdrawn; only approved is searched")
    approved_by: str | None
    approved_on: date | None
    source_path: str | None
    chunk_count: int
    updated_at: datetime


class ChunkRead(OutputModel):
    id: uuid.UUID
    position: int
    heading: str
    audience: str
    content: str
    word_count: int


class DocumentDetail(DocumentRead):
    chunks: list[ChunkRead]


class StatusChange(InputModel):
    status: Literal["approved", "withdrawn"]


class SearchHit(OutputModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    title: str
    heading: str
    version: str
    doc_type: str
    category: str
    excerpt: str
