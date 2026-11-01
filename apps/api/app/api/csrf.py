from __future__ import annotations

from fastapi import Request

from app.api.deps import SettingsDep
from app.core.csrf import csrf_failure
from app.core.errors import PermissionDeniedError


async def csrf_protect(request: Request, settings: SettingsDep) -> None:
    """Router-level dependency: rejects cross-site state-changing requests."""
    headers = {k.lower(): v for k, v in request.headers.items()}
    reason = csrf_failure(request.method, headers, settings.allowed_origins)
    if reason is not None:
        raise PermissionDeniedError(f"Request blocked: {reason}.", code="CSRF_FAILED")
