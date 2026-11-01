"""Authentication and account use cases. Each public function is one transaction."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta

import structlog
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import service as audit
from app.core.config import Settings
from app.core.errors import (
    AuthenticationError,
    BusinessRuleError,
    ConflictError,
    FieldError,
    NotFoundError,
    PermissionDeniedError,
)
from app.crm.models import Customer
from app.engagement.models import OutboxMessage
from app.identity import bootstrap
from app.identity.models import PasswordResetToken, Role, User, UserRole, UserSession
from app.identity.passwords import PasswordService, password_problems
from app.identity.permissions import RoleName
from app.identity.principal import Principal
from app.identity.schemas import (
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    StaffUserCreate,
    UserRead,
)
from app.identity.sessions import create_session, revoke_all_sessions, utcnow
from app.identity.tokens import looks_like_token, new_token, token_digest
from app.tenancy.models import Organization

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class LoginResult:
    token: str
    user_id: uuid.UUID


def _password_error(problems: list[str]) -> BusinessRuleError:
    return BusinessRuleError(
        "Choose a stronger password.",
        code="WEAK_PASSWORD",
        errors=[FieldError(field="password", message=p) for p in problems],
    )


async def _default_org(session: AsyncSession, settings: Settings) -> Organization:
    org = (
        await session.execute(
            select(Organization).where(Organization.slug == settings.default_organization_slug)
        )
    ).scalar_one_or_none()
    if org is None:
        raise NotFoundError(
            "The organisation is not set up yet. Run the seed script.", code="ORG_NOT_CONFIGURED"
        )
    return org


async def register_customer(
    session: AsyncSession,
    settings: Settings,
    passwords: PasswordService,
    payload: RegisterRequest,
    ip: str | None,
    user_agent: str | None,
) -> LoginResult:
    problems = password_problems(payload.password, payload.email)
    if problems:
        raise _password_error(problems)

    async with session.begin():
        org = await _default_org(session, settings)
        email_taken = (
            await session.execute(
                select(User.id).where(User.organization_id == org.id, User.email == payload.email)
            )
        ).first()
        if email_taken:
            raise ConflictError(
                "An account with this email already exists. Sign in instead.", code="EMAIL_TAKEN"
            )

        # A staff-created customer record with this email or phone must not be linked to a
        # self-registered account without verification — that would expose their quotations.
        contact_conditions = [Customer.email == payload.email]
        if payload.phone:
            contact_conditions.append(Customer.phone == payload.phone)
        existing_customer = (
            await session.execute(
                select(Customer.id).where(
                    Customer.organization_id == org.id,
                    Customer.anonymized_at.is_(None),
                    or_(*contact_conditions),
                )
            )
        ).first()
        if existing_customer:
            raise ConflictError(
                "We already have your details on file. "
                "Please contact us so we can activate your account safely.",
                code="ACCOUNT_LINK_REQUIRED",
            )

        user = await bootstrap.create_user(
            session,
            passwords,
            organization_id=org.id,
            email=payload.email,
            full_name=payload.full_name,
            password=payload.password,
            role=RoleName.CUSTOMER,
            phone=payload.phone,
        )
        customer = Customer(
            organization_id=org.id,
            user_id=user.id,
            full_name=payload.full_name,
            email=payload.email,
            phone=payload.phone,
            marketing_consent=payload.marketing_consent,
            marketing_consent_at=utcnow() if payload.marketing_consent else None,
        )
        session.add(customer)
        await session.flush()
        user.last_login_at = utcnow()
        token = await create_session(session, settings, user.id, ip, user_agent)
        audit.record(
            session,
            organization_id=org.id,
            action="user.registered",
            entity_type="user",
            entity_id=user.id,
            actor_id=user.id,
            after={"role": RoleName.CUSTOMER.value, "customer_id": customer.id},
            ip=ip,
        )
    return LoginResult(token=token, user_id=user.id)


async def login(
    session: AsyncSession,
    settings: Settings,
    passwords: PasswordService,
    payload: LoginRequest,
    ip: str | None,
    user_agent: str | None,
) -> LoginResult:
    async with session.begin():
        org = await _default_org(session, settings)
        user = (
            await session.execute(
                select(User).where(User.organization_id == org.id, User.email == payload.email)
            )
        ).scalar_one_or_none()
        # Always run one hash verification, whether or not the account exists (timing-safe).
        valid = passwords.verify(user.password_hash if user else None, payload.password)
        if user is None or not valid or not user.is_active:
            audit.record(
                session,
                organization_id=org.id,
                action="auth.login_failed",
                entity_type="user",
                entity_id=user.id if user else None,
                ip=ip,
            )
            logger.info("login_failed", user_id=str(user.id) if user else None)
            # Generic message: never reveal whether the email exists or the account is disabled.
            failure = AuthenticationError(
                "Incorrect email or password.", code="INVALID_CREDENTIALS"
            )
        else:
            failure = None
            if passwords.needs_rehash(user.password_hash):
                user.password_hash = passwords.hash(payload.password)
            user.last_login_at = utcnow()
            token = await create_session(session, settings, user.id, ip, user_agent)
            audit.record(
                session,
                organization_id=org.id,
                action="auth.login",
                entity_type="user",
                entity_id=user.id,
                actor_id=user.id,
                ip=ip,
            )
    # Raise after commit so the failed-login audit row is kept.
    if failure is not None:
        raise failure
    assert user is not None  # for the type checker  # noqa: S101
    return LoginResult(token=token, user_id=user.id)


async def logout(session: AsyncSession, principal: Principal) -> None:
    async with session.begin():
        await session.execute(delete(UserSession).where(UserSession.id == principal.session_id))
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="auth.logout",
            entity_type="user",
            entity_id=principal.user_id,
            actor=principal,
        )


async def request_password_reset(
    session: AsyncSession, settings: Settings, email: str, ip: str | None
) -> None:
    """Always succeeds from the caller's view (no account enumeration)."""
    async with session.begin():
        org = await _default_org(session, settings)
        user = (
            await session.execute(
                select(User).where(
                    User.organization_id == org.id, User.email == email, User.is_active.is_(True)
                )
            )
        ).scalar_one_or_none()
        if user is None:
            return
        token = new_token()
        session.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=token_digest(token),
                expires_at=utcnow() + timedelta(minutes=settings.password_reset_ttl_minutes),
            )
        )
        # Delivered by the outbox dispatcher. The link is the only place the raw token exists.
        session.add(
            OutboxMessage(
                organization_id=org.id,
                channel="email",
                recipient=user.email,
                template="password_reset",
                payload={
                    "full_name": user.full_name,
                    "reset_url": f"{settings.frontend_base_url}/reset-password?token={token}",
                    "expires_in_minutes": settings.password_reset_ttl_minutes,
                },
            )
        )
        audit.record(
            session,
            organization_id=org.id,
            action="auth.password_reset_requested",
            entity_type="user",
            entity_id=user.id,
            ip=ip,
        )


async def reset_password(
    session: AsyncSession, passwords: PasswordService, payload: ResetPasswordRequest, ip: str | None
) -> None:
    invalid = BusinessRuleError(
        "This reset link is invalid or has expired.", code="INVALID_RESET_TOKEN"
    )
    if not looks_like_token(payload.token):
        raise invalid
    async with session.begin():
        row = (
            await session.execute(
                select(PasswordResetToken, User)
                .join(User, User.id == PasswordResetToken.user_id)
                .where(PasswordResetToken.token_hash == token_digest(payload.token))
                .with_for_update(of=PasswordResetToken)
            )
        ).first()
        if row is None:
            raise invalid
        reset, user = row
        if reset.used_at is not None or reset.expires_at <= utcnow() or not user.is_active:
            raise invalid
        problems = password_problems(payload.password, user.email)
        if problems:
            raise _password_error(problems)
        user.password_hash = passwords.hash(payload.password)
        user.password_changed_at = utcnow()
        user.version += 1
        reset.used_at = utcnow()
        await revoke_all_sessions(session, user.id)  # sign out everywhere after a reset
        audit.record(
            session,
            organization_id=user.organization_id,
            action="auth.password_reset",
            entity_type="user",
            entity_id=user.id,
            actor_id=user.id,
            ip=ip,
        )


# ------------------------------------------------------------------ admin user management


async def _user_read(session: AsyncSession, user: User) -> UserRead:
    role = (
        await session.execute(
            select(Role.name)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(UserRole.user_id == user.id)
        )
    ).scalar_one()
    return UserRead(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=role,
        is_active=user.is_active,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )


async def list_users(session: AsyncSession, principal: Principal) -> list[UserRead]:
    async with session.begin():
        users = (
            (
                await session.execute(
                    select(User)
                    .where(User.organization_id == principal.organization_id)
                    .order_by(User.created_at)
                )
            )
            .scalars()
            .all()
        )
        return [await _user_read(session, u) for u in users]


async def create_staff_user(
    session: AsyncSession,
    passwords: PasswordService,
    principal: Principal,
    payload: StaffUserCreate,
) -> UserRead:
    problems = password_problems(payload.password, payload.email)
    if problems:
        raise _password_error(problems)
    async with session.begin():
        exists = (
            await session.execute(
                select(User.id).where(
                    User.organization_id == principal.organization_id, User.email == payload.email
                )
            )
        ).first()
        if exists:
            raise ConflictError("A user with this email already exists.", code="EMAIL_TAKEN")
        user = await bootstrap.create_user(
            session,
            passwords,
            organization_id=principal.organization_id,
            email=payload.email,
            full_name=payload.full_name,
            password=payload.password,
            role=RoleName(payload.role),
        )
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="user.created",
            entity_type="user",
            entity_id=user.id,
            actor=principal,
            after={"email": user.email, "role": payload.role},
        )
        await session.refresh(user)
        return await _user_read(session, user)


async def _load_org_user(session: AsyncSession, principal: Principal, user_id: uuid.UUID) -> User:
    user = (
        await session.execute(
            select(User)
            .where(User.id == user_id, User.organization_id == principal.organization_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found.")
    return user


async def _active_admin_count(session: AsyncSession, organization_id: uuid.UUID) -> int:
    return (
        await session.execute(
            select(func.count())
            .select_from(User)
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                User.organization_id == organization_id,
                User.is_active.is_(True),
                Role.name == RoleName.ADMIN.value,
            )
        )
    ).scalar_one()


async def change_role(
    session: AsyncSession, principal: Principal, user_id: uuid.UUID, new_role: str
) -> UserRead:
    async with session.begin():
        user = await _load_org_user(session, principal, user_id)
        current = await _user_read(session, user)
        if current.role == RoleName.CUSTOMER.value:
            raise BusinessRuleError(
                "Customer accounts cannot be given staff roles.", code="ROLE_NOT_ALLOWED"
            )
        if (
            current.role == RoleName.ADMIN.value
            and new_role != RoleName.ADMIN.value
            and await _active_admin_count(session, principal.organization_id) <= 1
        ):
            raise BusinessRuleError(
                "You cannot remove the last active administrator.", code="LAST_ADMIN"
            )
        role = await bootstrap.role_by_name(session, principal.organization_id, RoleName(new_role))
        await session.execute(
            update(UserRole).where(UserRole.user_id == user.id).values(role_id=role.id)
        )
        user.version += 1
        await revoke_all_sessions(session, user.id)  # permissions change: force a fresh sign-in
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="user.role_changed",
            entity_type="user",
            entity_id=user.id,
            actor=principal,
            before={"role": current.role},
            after={"role": new_role},
        )
        await session.flush()
        return await _user_read(session, user)


async def deactivate_user(
    session: AsyncSession, principal: Principal, user_id: uuid.UUID
) -> UserRead:
    if user_id == principal.user_id:
        raise PermissionDeniedError(
            "You cannot deactivate your own account.", code="SELF_DEACTIVATION"
        )
    async with session.begin():
        user = await _load_org_user(session, principal, user_id)
        role = (await _user_read(session, user)).role
        if (
            role == RoleName.ADMIN.value
            and user.is_active
            and await _active_admin_count(session, principal.organization_id) <= 1
        ):
            raise BusinessRuleError(
                "You cannot deactivate the last active administrator.", code="LAST_ADMIN"
            )
        user.is_active = False
        user.version += 1
        await revoke_all_sessions(session, user.id)
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="user.deactivated",
            entity_type="user",
            entity_id=user.id,
            actor=principal,
        )
        await session.flush()
        return await _user_read(session, user)
