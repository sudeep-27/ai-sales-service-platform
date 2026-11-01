from __future__ import annotations

import uuid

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
