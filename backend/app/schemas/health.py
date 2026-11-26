"""Health check response schema."""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Standard health check payload."""

    status: str
    service: str
    version: str
    environment: str
    database: str
    supabase_configured: bool
    ai_provider: str
