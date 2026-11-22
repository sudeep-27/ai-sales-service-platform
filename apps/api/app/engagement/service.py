"""In-app notifications. Writers call `notify_role` inside their own transaction, so a
notification exists only if the business change that caused it was committed."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.core.timeutil import utcnow
from app.engagement.models import Notification, OutboxMessage
from app.identity.models import Role, User, UserRole
from app.identity.permissions import RoleName
from app.identity.principal import Principal


@dataclass(frozen=True, slots=True)
class NotificationContent:
    kind: str
    title: str
    body: str | None = None
    link: str | None = None
    entity_type: str | None = None
    entity_id: uuid.UUID | None = None


async def notify_role(
    session: AsyncSession,
    organization_id: uuid.UUID,
    role: RoleName,
    content: NotificationContent,
) -> int:
    """Create one notification per active user holding `role`. Returns how many."""
    user_ids = (
        (
            await session.execute(
                select(User.id)
                .join(UserRole, UserRole.user_id == User.id)
                .join(Role, Role.id == UserRole.role_id)
                .where(
                    User.organization_id == organization_id,
                    User.is_active.is_(True),
                    Role.name == role.value,
                )
            )
        )
        .scalars()
        .all()
    )
    return await notify_users(session, organization_id, list(user_ids), content)


async def notify_users(
    session: AsyncSession,
    organization_id: uuid.UUID,
    user_ids: list[uuid.UUID],
    content: NotificationContent,
) -> int:
    """Create one notification per listed user, in the caller's transaction."""
    for user_id in user_ids:
        session.add(
            Notification(
                organization_id=organization_id,
                user_id=user_id,
                kind=content.kind,
                title=content.title,
                body=content.body,
                link=content.link,
                entity_type=content.entity_type,
                entity_id=content.entity_id,
            )
        )
    return len(user_ids)


def enqueue_email(
    session: AsyncSession,
    organization_id: uuid.UUID,
    *,
    recipient: str,
    template: str,
    payload: dict[str, str | int | None],
) -> None:
    """Queue an email in the caller's transaction; the outbox dispatcher sends it later, so a
    failed or slow mail server never blocks or rolls back the business change (rule 9)."""
    session.add(
        OutboxMessage(
            organization_id=organization_id,
            channel="email",
            recipient=recipient,
            template=template,
            payload=payload,
        )
    )


@dataclass(frozen=True, slots=True)
class NotificationPage:
    items: list[Notification]
    #: the user's unread notifications (for the bell), whatever the filter
    unread: int
    #: notifications matching the filter
    total: int


async def list_for_user(
    session: AsyncSession,
    principal: Principal,
    *,
    unread_only: bool,
    limit: int,
    offset: int = 0,
) -> NotificationPage:
    mine = Notification.user_id == principal.user_id
    unread_filter = Notification.read_at.is_(None)
    filters = [mine, unread_filter] if unread_only else [mine]
    async with session.begin():
        query = (
            select(Notification)
            .where(*filters)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await session.execute(query)).scalars())
        unread = (
            await session.execute(
                select(func.count()).select_from(Notification).where(mine, unread_filter)
            )
        ).scalar_one()
        total = (
            unread
            if unread_only
            else (
                await session.execute(select(func.count()).select_from(Notification).where(mine))
            ).scalar_one()
        )
    return NotificationPage(items=items, unread=unread, total=total)


async def mark_read(
    session: AsyncSession, principal: Principal, notification_id: uuid.UUID
) -> Notification:
    async with session.begin():
        notification = (
            await session.execute(
                select(Notification).where(
                    Notification.id == notification_id,
                    Notification.user_id == principal.user_id,  # never someone else's
                )
            )
        ).scalar_one_or_none()
        if notification is None:
            raise NotFoundError("Notification not found.")
        if notification.read_at is None:
            notification.read_at = utcnow()
        await session.flush()
    return notification


async def mark_all_read(session: AsyncSession, principal: Principal) -> int:
    async with session.begin():
        result = await session.execute(
            update(Notification)
            .where(Notification.user_id == principal.user_id, Notification.read_at.is_(None))
            .values(read_at=utcnow())
        )
    return int(getattr(result, "rowcount", 0) or 0)
