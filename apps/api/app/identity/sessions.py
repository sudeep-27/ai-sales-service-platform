"""Server-side session lifecycle: create, resolve, revoke."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.crm.models import Customer
from app.identity.models import Role, RolePermission, User, UserRole, UserSession
from app.identity.permissions import RoleName
from app.identity.principal import Principal
from app.identity.tokens import looks_like_token, new_token, token_digest

TOUCH_INTERVAL = timedelta(minutes=5)


def utcnow() -> datetime:
    return datetime.now(UTC)


async def create_session(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    ip: str | None,
    user_agent: str | None,
) -> str:
    """Create a session row and return the raw token (never stored)."""
    token = new_token()
    now = utcnow()
    session.add(
        UserSession(
            user_id=user_id,
            token_hash=token_digest(token),
            created_at=now,
            last_seen_at=now,
            expires_at=now + timedelta(hours=settings.session_absolute_ttl_hours),
            ip=ip,
            user_agent=(user_agent or "")[:300] or None,
        )
    )
    return token


async def revoke_session(session: AsyncSession, token: str) -> None:
    if looks_like_token(token):
        await session.execute(
            delete(UserSession).where(UserSession.token_hash == token_digest(token))
        )


async def revoke_all_sessions(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(delete(UserSession).where(UserSession.user_id == user_id))


async def resolve_principal(
    session: AsyncSession, settings: Settings, token: str
) -> Principal | None:
    """Return the principal for a valid, unexpired, non-idle session of an active user."""
    if not looks_like_token(token):
        return None
    now = utcnow()
    idle_cutoff = now - timedelta(hours=settings.session_idle_ttl_hours)
    row = (
        await session.execute(
            select(UserSession, User, Role)
            .join(User, User.id == UserSession.user_id)
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                UserSession.token_hash == token_digest(token),
                UserSession.expires_at > now,
                UserSession.last_seen_at > idle_cutoff,
                User.is_active.is_(True),
            )
        )
    ).first()
    if row is None:
        return None
    user_session, user, role = row
    try:
        role_name = RoleName(role.name)
    except ValueError:
        return None  # unknown custom role: deny rather than guess

    permission_codes = (
        await session.execute(
            select(RolePermission.permission_code).where(RolePermission.role_id == role.id)
        )
    ).scalars()
    customer_id = None
    if role_name is RoleName.CUSTOMER:
        customer_id = (
            await session.execute(select(Customer.id).where(Customer.user_id == user.id))
        ).scalar_one_or_none()

    if now - user_session.last_seen_at > TOUCH_INTERVAL:
        await session.execute(
            update(UserSession).where(UserSession.id == user_session.id).values(last_seen_at=now)
        )

    return Principal(
        user_id=user.id,
        organization_id=user.organization_id,
        session_id=user_session.id,
        email=user.email,
        full_name=user.full_name,
        role=role_name,
        permissions=frozenset(permission_codes),
        customer_id=customer_id,
    )
