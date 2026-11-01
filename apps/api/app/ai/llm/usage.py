"""Recording AI calls and keeping each organisation within its monthly token budget."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm.models import AIInteraction


def _month_start(now: datetime) -> datetime:
    return now.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


async def tokens_this_month(
    session: AsyncSession, organization_id: uuid.UUID, now: datetime
) -> int:
    total = (
        await session.execute(
            select(
                func.coalesce(func.sum(AIInteraction.input_tokens + AIInteraction.output_tokens), 0)
            ).where(
                AIInteraction.organization_id == organization_id,
                AIInteraction.created_at >= _month_start(now),
            )
        )
    ).scalar_one()
    return int(total)


def record(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    feature: str,
    provider: str,
    model: str,
    prompt_version: str,
    status: str,
    request_redacted: dict[str, Any],
    response: dict[str, Any] | None = None,
    error: str | None = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    latency_ms: int | None = None,
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
) -> AIInteraction:
    row = AIInteraction(
        organization_id=organization_id,
        feature=feature,
        provider=provider,
        model=model,
        prompt_version=prompt_version,
        status=status,
        request_redacted=request_redacted,
        response=response,
        error=error[:500] if error else None,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        latency_ms=latency_ms,
        entity_type=entity_type,
        entity_id=entity_id,
    )
    session.add(row)
    return row
