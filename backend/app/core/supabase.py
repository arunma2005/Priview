"""Supabase Auth and Storage integration boundary (scaffolded for M0)."""

from dataclasses import dataclass

from app.core.config import Settings


@dataclass(frozen=True)
class SupabaseStatus:
    """Represents whether Supabase Auth & Storage credentials are configured."""

    configured: bool
    storage_bucket: str


def get_supabase_status(settings: Settings) -> SupabaseStatus:
    """Return current Supabase configuration status without requiring live credentials."""
    return SupabaseStatus(
        configured=settings.is_supabase_configured,
        storage_bucket=settings.supabase_storage_bucket,
    )
