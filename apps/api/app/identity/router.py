from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.deps import RateLimiterDep, SessionDep, SettingsDep, client_ip
from app.core.config import Settings
from app.identity import service
from app.identity.dependencies import PrincipalDep, require
from app.identity.passwords import PasswordService
from app.identity.principal import Principal
from app.identity.schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    MeResponse,
    RegisterRequest,
    ResetPasswordRequest,
    StaffUserCreate,
    UserRead,
    UserRoleUpdate,
)
from app.identity.sessions import resolve_principal

router = APIRouter(tags=["auth"])


def get_passwords(request: Request) -> PasswordService:
    passwords: PasswordService = request.app.state.passwords
    return passwords


PasswordsDep = Annotated[PasswordService, Depends(get_passwords)]


def _set_session_cookie(response: Response, settings: Settings, token: str) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=settings.session_absolute_ttl_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def _clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )


def _me(principal: Principal) -> MeResponse:
    return MeResponse(
        id=principal.user_id,
        email=principal.email,
        full_name=principal.full_name,
        role=principal.role.value,
        permissions=sorted(principal.permissions),
        customer_id=principal.customer_id,
    )


async def _me_for_token(request: Request, settings: Settings, token: str) -> MeResponse:
    async with request.app.state.db.session_factory() as s, s.begin():
        principal = await resolve_principal(s, settings, token)
    assert principal is not None  # the session was created moments ago  # noqa: S101
    return _me(principal)


def _limit(limiter: RateLimiterDep, settings: Settings, key: str) -> None:
    if settings.rate_limit_enabled:
        limiter.hit(key, settings.login_attempts_per_window, settings.login_window_seconds)


@router.post("/auth/register", response_model=MeResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    passwords: PasswordsDep,
    limiter: RateLimiterDep,
) -> MeResponse:
    _limit(limiter, settings, f"register:{client_ip(request)}")
    result = await service.register_customer(
        session, settings, passwords, payload, client_ip(request), request.headers.get("user-agent")
    )
    _set_session_cookie(response, settings, result.token)
    return await _me_for_token(request, settings, result.token)


@router.post("/auth/login", response_model=MeResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    passwords: PasswordsDep,
    limiter: RateLimiterDep,
) -> MeResponse:
    ip = client_ip(request)
    # Two buckets: per account (stops password guessing) and per IP (stops spraying).
    _limit(limiter, settings, f"login:account:{payload.email.lower()}")
    _limit(limiter, settings, f"login:ip:{ip}")
    result = await service.login(
        session, settings, passwords, payload, ip, request.headers.get("user-agent")
    )
    limiter.reset(f"login:account:{payload.email.lower()}")
    _set_session_cookie(response, settings, result.token)
    return await _me_for_token(request, settings, result.token)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    principal: PrincipalDep, session: SessionDep, settings: SettingsDep, response: Response
) -> None:
    await service.logout(session, principal)
    _clear_session_cookie(response, settings)


@router.get("/auth/me", response_model=MeResponse)
async def me(principal: PrincipalDep) -> MeResponse:
    return _me(principal)


@router.post("/auth/password/forgot", status_code=status.HTTP_202_ACCEPTED)
async def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    limiter: RateLimiterDep,
) -> dict[str, str]:
    _limit(limiter, settings, f"forgot:{client_ip(request)}")
    await service.request_password_reset(session, settings, payload.email, client_ip(request))
    return {"detail": "If an account exists for that email, a reset link is on its way."}


@router.post("/auth/password/reset", status_code=status.HTTP_204_NO_CONTENT)
async def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    passwords: PasswordsDep,
    limiter: RateLimiterDep,
) -> None:
    _limit(limiter, settings, f"reset:{client_ip(request)}")
    await service.reset_password(session, passwords, payload, client_ip(request))


# ------------------------------------------------------------------ users (admin)

UserManager = Annotated[Principal, Depends(require("user:manage"))]


@router.get("/users", response_model=list[UserRead], tags=["users"])
async def list_users(principal: UserManager, session: SessionDep) -> list[UserRead]:
    return await service.list_users(session, principal)


@router.post("/users", response_model=UserRead, status_code=status.HTTP_201_CREATED, tags=["users"])
async def create_user(
    payload: StaffUserCreate, principal: UserManager, session: SessionDep, passwords: PasswordsDep
) -> UserRead:
    return await service.create_staff_user(session, passwords, principal, payload)


@router.patch("/users/{user_id}/role", response_model=UserRead, tags=["users"])
async def change_role(
    user_id: uuid.UUID, payload: UserRoleUpdate, principal: UserManager, session: SessionDep
) -> UserRead:
    return await service.change_role(session, principal, user_id, payload.role)


@router.post("/users/{user_id}/deactivate", response_model=UserRead, tags=["users"])
async def deactivate(user_id: uuid.UUID, principal: UserManager, session: SessionDep) -> UserRead:
    return await service.deactivate_user(session, principal, user_id)
