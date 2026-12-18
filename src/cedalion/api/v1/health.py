"""Health and component readiness endpoints."""

from fastapi import APIRouter, Depends

from cedalion.api.deps import AppContainer, get_container
from cedalion.schemas.common import HealthResponse, ReadinessResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness check")
async def health(container: AppContainer = Depends(get_container)) -> HealthResponse:
    """Verify the FastAPI service process is alive and responsive."""
    return HealthResponse(
        status="ok",
        service=container.settings.app_name,
        version=container.settings.version,
        env=container.settings.env,
    )


@router.get("/readiness", response_model=ReadinessResponse, summary="Component readiness check")
async def readiness(container: AppContainer = Depends(get_container)) -> ReadinessResponse:
    """Report detailed readiness across CV, ISL ML, STT, Sign Kit, RAG, and safety modules."""
    return container.readiness_report()
