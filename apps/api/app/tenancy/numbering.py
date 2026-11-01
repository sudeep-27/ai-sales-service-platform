"""Human-readable document numbers (QT-2026-00001). The upsert takes a row lock, so
concurrent requests always receive distinct, increasing numbers."""

from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timeutil import utcnow

PREFIXES = {
    "quotation": "QT",
    "order": "SO",
    "payment": "PY",
    "ticket": "TK",
    "lead": "LD",
    "job": "JB",
}

_NEXT_SQL = text(
    """
    INSERT INTO document_sequences (organization_id, doc_type, year, last_value)
    VALUES (:org, :doc_type, :year, 1)
    ON CONFLICT (organization_id, doc_type, year)
    DO UPDATE SET last_value = document_sequences.last_value + 1
    RETURNING last_value
    """
)


async def next_document_number(
    session: AsyncSession, organization_id: uuid.UUID, doc_type: str
) -> str:
    year = utcnow().year
    value = (
        await session.execute(
            _NEXT_SQL, {"org": organization_id, "doc_type": doc_type, "year": year}
        )
    ).scalar_one()
    return f"{PREFIXES[doc_type]}-{year}-{value:05d}"
