"""Factory for creating configured LLMProvider instances."""

from __future__ import annotations

from app.core.config import Settings, get_settings
from app.services.ai.base import LLMProvider
from app.services.ai.gemini import AIConfigurationError, GeminiLLMProvider


def get_llm_provider(settings: Settings | None = None) -> LLMProvider:
    """Instantiate the configured LLMProvider from application settings."""
    cfg = settings or get_settings()
    provider = cfg.ai_provider.strip().lower()

    if provider in ("none", ""):
        raise AIConfigurationError(
            "No AI provider is enabled. Set AI_PROVIDER=gemini and GEMINI_API_KEY."
        )

    if provider == "gemini":
        return GeminiLLMProvider(
            api_key=cfg.effective_gemini_api_key,
            model=cfg.effective_gemini_model,
            timeout_seconds=cfg.ai_timeout_seconds,
        )

    raise AIConfigurationError(f"Unsupported AI provider: '{cfg.ai_provider}'.")
