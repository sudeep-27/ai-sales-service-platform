"""Create an organisation with its system roles and permissions (idempotent).

Used by the seed script, tests and first-time setup. Permission codes themselves are
inserted by migration 0002; this links them to roles from the code matrix.
"""

from __future__ import annotations

import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.identity.models import Role, RolePermission, User, UserRole
from app.identity.passwords import PasswordService
from app.identity.permissions import ROLE_DESCRIPTIONS, ROLE_PERMISSIONS, RoleName
from app.tenancy.models import Organization

DEFAULT_SETTINGS = {"discount_approval_limit_percent": "10.00", "quote_validity_days": 30}


async def ensure_organization(session: AsyncSession, slug: str, name: str) -> Organization:
    org = (
        await session.execute(select(Organization).where(Organization.slug == slug))
    ).scalar_one_or_none()
    if org is None:
        org = Organization(slug=slug, name=name, settings=dict(DEFAULT_SETTINGS))
        session.add(org)
        await session.flush()
    await sync_roles(session, org.id)
    return org


async def sync_roles(session: AsyncSession, organization_id: uuid.UUID) -> dict[RoleName, Role]:
    roles: dict[RoleName, Role] = {}
    for role_name, permissions in ROLE_PERMISSIONS.items():
        role = (
            await session.execute(
                select(Role).where(
                    Role.organization_id == organization_id, Role.name == role_name.value
                )
            )
        ).scalar_one_or_none()
        if role is None:
            role = Role(
                organization_id=organization_id,
                name=role_name.value,
                description=ROLE_DESCRIPTIONS[role_name],
                is_system=True,
            )
            session.add(role)
            await session.flush()
        await session.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
        session.add_all(
            RolePermission(role_id=role.id, permission_code=code) for code in sorted(permissions)
        )
        roles[role_name] = role
    await session.flush()
    return roles


async def role_by_name(session: AsyncSession, organization_id: uuid.UUID, name: RoleName) -> Role:
    return (
        await session.execute(
            select(Role).where(Role.organization_id == organization_id, Role.name == name.value)
        )
    ).scalar_one()


async def create_user(
    session: AsyncSession,
    passwords: PasswordService,
    *,
    organization_id: uuid.UUID,
    email: str,
    full_name: str,
    password: str,
    role: RoleName,
    phone: str | None = None,
) -> User:
    user = User(
        organization_id=organization_id,
        email=email,
        full_name=full_name,
        phone=phone,
        password_hash=passwords.hash(password),
    )
    session.add(user)
    await session.flush()
    session.add(
        UserRole(user_id=user.id, role_id=(await role_by_name(session, organization_id, role)).id)
    )
    await session.flush()
    return user
