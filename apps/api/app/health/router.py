from __future__ import annotations

from fastapi import APIRouter, Response, status

from app.api.deps import DatabaseDep, SettingsDep
from app.health import service
from app.health.schemas import LivenessResponse, ReadinessResponse

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live", response_model=LivenessResponse, summary="Process is running")
async def live(settings: SettingsDep) -> LivenessResponse:
    return LivenessResponse(
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env.value,
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Database reachable and schema at the expected migration",
    responses={503: {"model": ReadinessResponse, "description": "Not ready"}},
)
async def ready(db: DatabaseDep, response: Response) -> ReadinessResponse:
    result = await service.readiness(db)
    if result.status != "ready":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result
