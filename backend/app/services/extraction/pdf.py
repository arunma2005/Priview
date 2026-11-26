"""PDF text extraction using PyMuPDF.

No OCR is performed. Password-protected PDFs are rejected clearly without
attempting to bypass encryption. Scanned pages without selectable text are
flagged and skipped.
"""

from __future__ import annotations

import io

import pymupdf

from app.schemas.document import ExtractionResult, ExtractionWarning
from app.services.extraction.utils import (
    RawSection,
    build_warnings,
    finalize_sections,
    is_quality_ok,
)

# Minimum chars on a page to count it as text-bearing
_MIN_PAGE_CHARS = 20


def extract_pdf(data: bytes) -> ExtractionResult:
    """Extract text and structure from a PDF byte payload."""
    extra_warnings: list[ExtractionWarning] = []

    try:
        doc = pymupdf.open(stream=io.BytesIO(data), filetype="pdf")
    except Exception as exc:
        return ExtractionResult(
            source_type="pdf",
            total_chars=0,
            total_pages=None,
            sections=[],
            plain_text="",
            warnings=[
                ExtractionWarning(
                    code="PDF_OPEN_ERROR",
                    message=f"Could not open PDF: {exc}",
                    severity="error",
                )
            ],
            quality_ok=False,
        )

    try:
        total_pages = doc.page_count

        if doc.needs_pass:
            return ExtractionResult(
                source_type="pdf",
                total_chars=0,
                total_pages=total_pages,
                sections=[],
                plain_text="",
                warnings=[
                    ExtractionWarning(
                        code="PASSWORD_PROTECTED_PDF",
                        message=(
                            "This PDF is password-protected. Please remove the password "
                            "or paste the policy text directly; Priview does not attempt "
                            "to bypass encryption."
                        ),
                        severity="error",
                    )
                ],
                quality_ok=False,
            )

        scanned_pages: list[int] = []
        raw_sections: list[RawSection] = []

        for page_num in range(total_pages):
            page = doc[page_num]

            blocks = page.get_text("dict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE)["blocks"]
            page_sections = _blocks_to_raw_sections(blocks, page_number=page_num + 1)

            page_text = " ".join(s.text for s in page_sections).strip()
            if len(page_text) < _MIN_PAGE_CHARS:
                scanned_pages.append(page_num + 1)
            else:
                raw_sections.extend(page_sections)
    finally:
        doc.close()

    if scanned_pages:
        if len(scanned_pages) == total_pages:
            extra_warnings.append(
                ExtractionWarning(
                    code="SCANNED_PDF_NO_OCR",
                    message=(
                        "This PDF appears to be entirely scanned (image-based). "
                        "No selectable text was found and OCR is not available. "
                        "Please provide a text-based PDF or paste the text directly."
                    ),
                    severity="error",
                )
            )
        else:
            extra_warnings.append(
                ExtractionWarning(
                    code="PARTIAL_SCANNED_PAGES",
                    message=(
                        f"Pages {scanned_pages} appear to be scanned or image-based "
                        "and were skipped (OCR not available)."
                    ),
                    severity="warning",
                )
            )

    sections, plain_text = finalize_sections(raw_sections)
    warnings = build_warnings(
        plain_text,
        source_type="pdf",
        extra=extra_warnings,
    )

    return ExtractionResult(
        source_type="pdf",
        total_chars=len(plain_text),
        total_pages=total_pages,
        sections=sections,
        plain_text=plain_text,
        warnings=warnings,
        quality_ok=is_quality_ok(warnings),
    )


def _blocks_to_raw_sections(blocks: list[dict], *, page_number: int) -> list[RawSection]:
    """Convert PyMuPDF text blocks to RawSection list."""
    sections: list[RawSection] = []
    current_heading: str | None = None
    current_lines: list[str] = []

    for block in blocks:
        if block.get("type") != 0:  # skip image blocks
            continue

        for line in block.get("lines", []):
            spans = line.get("spans", [])
            if not spans:
                continue

            line_text = "".join(s.get("text", "") for s in spans).strip()
            if not line_text:
                continue

            # Heuristic: bold/large span with short text is a heading
            max_size = max(s.get("size", 0) for s in spans)
            is_bold = any(s.get("flags", 0) & 16 for s in spans)  # bit 4 = bold
            looks_like_heading = (is_bold or max_size >= 13) and len(line_text) < 150

            if looks_like_heading:
                if current_lines:
                    sections.append(
                        RawSection(
                            heading=current_heading,
                            page=page_number,
                            text="\n".join(current_lines),
                        )
                    )
                    current_lines = []
                current_heading = line_text
            else:
                current_lines.append(line_text)

    if current_lines:
        sections.append(
            RawSection(
                heading=current_heading,
                page=page_number,
                text="\n".join(current_lines),
            )
        )

    return sections
