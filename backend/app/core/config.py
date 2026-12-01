"""Application configuration using Pydantic Settings."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables or `.env`."""

    model_config = SettingsConfigDict(
        env_file=_BACKEND_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Priview API"
    app_version: str = "0.1.0"
    environment: str = "development"
    api_v1_prefix: str = "/api/v1"

    # Document upload limits (default: 10 MB)
    max_upload_bytes: int = Field(
        default=10 * 1024 * 1024,
        gt=0,
        validation_alias="MAX_UPLOAD_BYTES",
    )

    cors_origins_raw: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173",
        validation_alias="CORS_ORIGINS",
    )

    # Database (optional in M0 local mode; required for Supabase PostgreSQL persistence)
    database_url: str = Field(default="", validation_alias="DATABASE_URL")

    # Supabase Auth & Storage (optional in M0 local mode)
    supabase_url: str = Field(default="", validation_alias="SUPABASE_URL")
    supabase_anon_key: str = Field(default="", validation_alias="SUPABASE_ANON_KEY")
    supabase_service_role_key: str = Field(default="", validation_alias="SUPABASE_SERVICE_ROLE_KEY")
    supabase_jwt_secret: str = Field(default="", validation_alias="SUPABASE_JWT_SECRET")
    supabase_storage_bucket: str = Field(
        default="policy-documents",
        validation_alias="SUPABASE_STORAGE_BUCKET",
    )

    # Provider-independent AI configuration
    ai_provider: str = Field(default="none", validation_alias="AI_PROVIDER")
    ai_model: str = Field(default="", validation_alias="AI_MODEL")
    ai_embedding_model: str = Field(default="", validation_alias="AI_EMBEDDING_MODEL")
    ai_api_key: str = Field(default="", validation_alias="AI_API_KEY")
    ai_timeout_seconds: float = Field(
        default=60.0,
        gt=0,
        validation_alias="AI_TIMEOUT_SECONDS",
    )
    analysis_max_input_chars: int = Field(
        default=200_000,
        gt=0,
        validation_alias="ANALYSIS_MAX_INPUT_CHARS",
    )

    # Gemini-specific configuration
    gemini_api_key: str = Field(default="", validation_alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-2.5-flash", validation_alias="GEMINI_MODEL")

    @property
    def effective_gemini_api_key(self) -> str:
        """Return the configured Gemini API key (GEMINI_API_KEY or AI_API_KEY)."""
        return self.gemini_api_key.strip() or self.ai_api_key.strip()

    @property
    def effective_gemini_model(self) -> str:
        """Return the configured Gemini model (AI_MODEL override or GEMINI_MODEL)."""
        return self.ai_model.strip() or self.gemini_model.strip() or "gemini-2.5-flash"

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins_raw.split(",") if origin.strip()]

    @property
    def is_database_configured(self) -> bool:
        return bool(self.database_url.strip())

    @property
    def is_supabase_configured(self) -> bool:
        return bool(self.supabase_url.strip() and self.supabase_anon_key.strip())


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
