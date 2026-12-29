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


@router.get(
    "/public-config",
    summary="Return ONLY public client-safe Supabase URL and publishable/anon key",
)
async def public_config() -> dict[str, str]:
    """Expose strictly client-safe Supabase connection values (never service-role or API secrets)."""
    import os
    from pathlib import Path

    url = os.environ.get("SUPABASE_URL", "").strip()
    key = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "").strip()
    if not (url and key):
        env_path = Path(".env")
        if env_path.is_file():
            for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                k, v = s.split("=", 1)
                k, v = k.strip(), v.strip().strip('"').strip("'")
                if k == "SUPABASE_URL" and not url:
                    url = v
                elif k == "SUPABASE_PUBLISHABLE_KEY" and not key:
                    key = v
    return {
        "supabase_url": url,
        "supabase_publishable_key": key,
    }
