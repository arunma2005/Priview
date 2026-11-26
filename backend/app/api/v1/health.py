"""Health check endpoint router."""

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.core.supabase import get_supabase_status
from app.db.session import check_database_connection
from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Service health check")
def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return service status and optional integration readiness."""
    supabase_status = get_supabase_status(settings)
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        database=check_database_connection(),
        supabase_configured=supabase_status.configured,
        ai_provider=settings.ai_provider,
    )
