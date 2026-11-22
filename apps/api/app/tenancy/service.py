from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import NotFoundError
from app.tenancy.models import Organization


async def default_organization_id(session: AsyncSession, settings: Settings) -> uuid.UUID:
    """Organisation used for anonymous/public requests in the single-tenant MVP (ADR-004)."""
    async with session.begin():
        org_id = (
            await session.execute(
                select(Organization.id).where(
                    Organization.slug == settings.default_organization_slug
                )
            )
        ).scalar_one_or_none()
    if org_id is None:
        raise NotFoundError("The organisation is not set up yet.", code="ORG_NOT_CONFIGURED")
    return org_id


async def organization_setting(session: AsyncSession, organization_id: uuid.UUID, key: str) -> Any:
    """One top-level entry of the organisation's settings JSON (None when absent). Runs in
    the caller's transaction."""
    settings = (
        await session.execute(
            select(Organization.settings).where(Organization.id == organization_id)
        )
    ).scalar_one_or_none()
    return (settings or {}).get(key)


async def set_organization_setting(
    session: AsyncSession, organization_id: uuid.UUID, key: str, value: Any
) -> Any:
    """Replace one top-level settings entry (None removes it) under a row lock; returns the
    previous value. Runs in the caller's transaction."""
    org = (
        await session.execute(
            select(Organization).where(Organization.id == organization_id).with_for_update()
        )
    ).scalar_one()
    settings = dict(org.settings or {})
    before = settings.get(key)
    if value is None:
        settings.pop(key, None)
    else:
        settings[key] = value
    org.settings = settings  # a new dict, so the JSONB change is detected
    return before
