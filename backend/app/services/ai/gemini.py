"""Google Gemini implementation of the provider-independent LLMProvider."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types

from app.services.ai.base import LLMProvider


class AIConfigurationError(RuntimeError):
    """Raised when AI provider credentials or configuration are missing/invalid."""


class AIProviderError(RuntimeError):
    """Raised when the upstream AI provider fails, times out, or returns invalid data."""


class GeminiLLMProvider(LLMProvider):
    """Concrete LLMProvider backed by the official Google GenAI SDK."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gemini-3.5-flash",
        timeout_seconds: float = 60.0,
        client: Any | None = None,
    ) -> None:
        clean_key = api_key.strip()
        if not clean_key and client is None:
            raise AIConfigurationError(
                "Gemini API key is missing. Set GEMINI_API_KEY in the backend environment."
            )
        clean_model = model.strip()
        if not clean_model:
            raise AIConfigurationError("Gemini model name must not be empty.")
        if timeout_seconds <= 0:
            raise AIConfigurationError("AI timeout_seconds must be positive.")

        # The Gemini REST API requires the "models/" prefix; normalise here so
        # callers can use either "gemini-3.8-flash" or "models/gemini-3.8-flash".
        self._model = clean_model if clean_model.startswith("models/") else f"models/{clean_model}"
        self._timeout_seconds = timeout_seconds
        self._client = client if client is not None else genai.Client(api_key=clean_key)

    @property
    def model(self) -> str:
        return self._model

    async def _call_generate(
        self,
        *,
        contents: str,
        config: genai_types.GenerateContentConfig,
    ) -> Any:
        try:
            return await asyncio.wait_for(
                self._client.aio.models.generate_content(
                    model=self._model,
                    contents=contents,
                    config=config,
                ),
                timeout=self._timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            raise AIProviderError(
                f"Gemini request timed out after {self._timeout_seconds:.0f}s."
            ) from exc
        except genai_errors.APIError as exc:
            status_code = getattr(exc, "code", None)
            detail = f" (status {status_code})" if status_code else ""
            raise AIProviderError(f"Gemini API error{detail}.") from exc
        except AIProviderError:
            raise
        except Exception as exc:
            raise AIProviderError("Gemini request failed unexpectedly.") from exc

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any],
    ) -> dict[str, Any]:
        """Generate a JSON object adhering to *response_schema*."""
        config = genai_types.GenerateContentConfig(
            system_instruction=system_prompt,
            response_mime_type="application/json",
            response_json_schema=response_schema,
            temperature=0.0,
        )
        response = await self._call_generate(contents=user_prompt, config=config)

        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, dict):
            return parsed

        raw_text = getattr(response, "text", None)
        if not isinstance(raw_text, str) or not raw_text.strip():
            raise AIProviderError("Gemini returned an empty structured response.")

        try:
            payload = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise AIProviderError("Gemini returned malformed JSON.") from exc

        if not isinstance(payload, dict):
            raise AIProviderError("Gemini structured response must be a JSON object.")

        return payload

    async def generate_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
    ) -> str:
        """Generate a plain-text response grounded in the supplied prompts."""
        config = genai_types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.2,
        )
        response = await self._call_generate(contents=user_prompt, config=config)

        raw_text = getattr(response, "text", None)
        if not isinstance(raw_text, str) or not raw_text.strip():
            raise AIProviderError("Gemini returned an empty text response.")

        return raw_text.strip()
