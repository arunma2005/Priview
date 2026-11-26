"""Provider-independent AI interfaces for LLM and embedding operations."""

from abc import ABC, abstractmethod
from typing import Any


class LLMProvider(ABC):
    """Abstract interface for structured and conversational LLM providers."""

    @abstractmethod
    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any],
    ) -> dict[str, Any]:
        """Generate a schema-validated JSON payload."""

    @abstractmethod
    async def generate_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
    ) -> str:
        """Generate a grounded text response."""


class EmbeddingProvider(ABC):
    """Abstract interface for text embedding providers (used with pgvector)."""

    @abstractmethod
    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Return vector embeddings for a batch of text chunks."""
