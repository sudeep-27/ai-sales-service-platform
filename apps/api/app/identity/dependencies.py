"""FastAPI dependencies for authentication and permission checks.

Every protected route declares `Depends(require("<permission>"))`. Record-level checks
("only your own quotations") happen in the services via the principal.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, Request

from app.api.deps import DatabaseDep, SettingsDep
from app.core.errors import AuthenticationError, PermissionDeniedError
from app.identity.principal import Principal
from app.identity.sessions import resolve_principal


async def get_optional_principal(
    request: Request, db: DatabaseDep, settings: SettingsDep
) -> Principal | None:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        return None
    # A separate short session keeps the request session free for the service's transaction.
    async with db.session_factory() as auth_session, auth_session.begin():
        return await resolve_principal(auth_session, settings, token)


async def get_principal(
    principal: Annotated[Principal | None, Depends(get_optional_principal)],
) -> Principal:
    if principal is None:
        raise AuthenticationError("Sign in to continue.")
    return principal


def require(*permissions: str) -> Callable[..., Awaitable[Principal]]:
    """Dependency factory: the caller must hold every listed permission."""

    async def checker(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        missing = [p for p in permissions if not principal.can(p)]
        if missing:
            raise PermissionDeniedError("You do not have permission to perform this action.")
        return principal

    checker.__name__ = f"require_{'_'.join(p.replace(':', '_') for p in permissions)}"
    return checker


OptionalPrincipalDep = Annotated[Principal | None, Depends(get_optional_principal)]
PrincipalDep = Annotated[Principal, Depends(get_principal)]
