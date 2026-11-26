"""Tests for backend configuration and SQLAlchemy/AI foundation."""

from app.core.config import Settings, get_settings
from app.db.base import Base


def test_settings_defaults_allow_local_run_without_credentials() -> None:
    settings = Settings(_env_file=None)
    assert settings.is_database_configured is False
    assert settings.is_supabase_configured is False
    assert settings.ai_provider == "none"
    assert settings.max_upload_bytes == 10 * 1024 * 1024


def test_settings_max_upload_bytes_is_configurable(monkeypatch) -> None:
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "2097152")
    get_settings.cache_clear()
    try:
        settings = get_settings()
        assert settings.max_upload_bytes == 2 * 1024 * 1024
    finally:
        get_settings.cache_clear()


def test_sqlalchemy_metadata_has_naming_convention() -> None:
    assert "pk" in Base.metadata.naming_convention
    assert "fk" in Base.metadata.naming_convention
