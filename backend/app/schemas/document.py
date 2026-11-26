"""Pydantic schemas for document submission and extraction."""

from __future__ import annotations

from enum import Enum
from typing import Annotated

from pydantic import BaseModel, Field, field_validator


class SupportedMimeType(str, Enum):
    PDF = "application/pdf"
    DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    TXT = "text/plain"


SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}
SUPPORTED_MIME_TYPES = {t.value for t in SupportedMimeType}


class ExtractionWarning(BaseModel):
    """A single quality or structural warning produced during extraction."""

    code: str
    message: str
    severity: str  # "info" | "warning" | "error"


class DocumentSection(BaseModel):
    """A structural section with stable ID, optional heading/page, and exact text offsets."""

    section_id: str
    heading: str | None = None
    page: int | None = None
    start_offset: int = Field(ge=0)
    end_offset: int = Field(ge=0)
    text: str


class ExtractionResult(BaseModel):
    """Full extraction output returned to the caller."""

    title: str | None = None
    source_type: str  # "pdf" | "docx" | "txt" | "paste" | "unknown"
    total_chars: int
    total_pages: int | None = None
    sections: list[DocumentSection]
    plain_text: str
    warnings: list[ExtractionWarning] = Field(default_factory=list)
    quality_ok: bool  # False when extraction is materially incomplete


class SubmitTextRequest(BaseModel):
    """Request body for pasting raw text directly."""

    text: Annotated[str, Field(min_length=1, max_length=500_000)]
    title: Annotated[str | None, Field(default=None, max_length=200)] = None

    @field_validator("text")
    @classmethod
    def text_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Pasted text cannot be empty or whitespace-only.")
        return value

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class ExtractionResponse(BaseModel):
    """API response for both upload and paste routes."""

    extraction: ExtractionResult
