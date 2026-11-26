"""Public extraction dispatcher."""

from __future__ import annotations

from app.schemas.document import ExtractionResult, ExtractionWarning
from app.services.extraction.docx import extract_docx
from app.services.extraction.pdf import extract_pdf
from app.services.extraction.txt import extract_text


def _normalize_title(title: str | None) -> str | None:
    if title is None:
        return None
    stripped = title.strip()
    return stripped or None


def extract_from_bytes(
    data: bytes,
    *,
    mime_type: str,
    filename: str = "",
    title: str | None = None,
) -> ExtractionResult:
    """Dispatch extraction by MIME type or file extension fallback."""
    mime = mime_type.lower().strip()
    clean_title = _normalize_title(title)

    if mime == "application/pdf" or filename.lower().endswith(".pdf"):
        result = extract_pdf(data)
        return result.model_copy(update={"title": clean_title})

    if (
        mime == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        or filename.lower().endswith(".docx")
    ):
        result = extract_docx(data)
        return result.model_copy(update={"title": clean_title})

    if mime.startswith("text/") or filename.lower().endswith((".txt", ".md")):
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            try:
                text = data.decode("latin-1")
            except Exception:
                return ExtractionResult(
                    title=clean_title,
                    source_type="txt",
                    total_chars=0,
                    total_pages=None,
                    sections=[],
                    plain_text="",
                    warnings=[
                        ExtractionWarning(
                            code="ENCODING_ERROR",
                            message="Could not decode text file. Ensure it is UTF-8 or Latin-1 encoded.",
                            severity="error",
                        )
                    ],
                    quality_ok=False,
                )
        result = extract_text(text)
        return result.model_copy(update={"title": clean_title})

    return ExtractionResult(
        title=clean_title,
        source_type="unknown",
        total_chars=0,
        total_pages=None,
        sections=[],
        plain_text="",
        warnings=[
            ExtractionWarning(
                code="UNSUPPORTED_TYPE",
                message=(
                    f"File type '{mime_type}' is not supported. "
                    "Please upload a PDF, DOCX, or plain-text file."
                ),
                severity="error",
            )
        ],
        quality_ok=False,
    )


def extract_from_paste(text: str, *, title: str | None = None) -> ExtractionResult:
    """Extract from directly pasted text."""
    result = extract_text(text)
    return result.model_copy(
        update={
            "title": _normalize_title(title),
            "source_type": "paste",
            "total_pages": None,
        }
    )
