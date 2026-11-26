"""Plain-text / Markdown extraction.

Splits into sections on Markdown headings or short ALL-CAPS lines.
"""

from __future__ import annotations

import re

from app.schemas.document import ExtractionResult
from app.services.extraction.utils import (
    RawSection,
    build_warnings,
    finalize_sections,
    is_quality_ok,
)

_MD_HEADING = re.compile(r"^#{1,6}\s+(.+)$")
_CAPS_HEADING = re.compile(r"^[A-Z][A-Z\s\d\-:]{3,60}$")


def extract_text(raw: str) -> ExtractionResult:
    """Extract structure from plain text or Markdown."""
    raw_sections: list[RawSection] = []
    current_heading: str | None = None
    current_lines: list[str] = []

    for line in raw.splitlines():
        stripped = line.strip()

        md_match = _MD_HEADING.match(stripped)
        caps_match = _CAPS_HEADING.match(stripped) if stripped else None

        if md_match:
            if current_lines:
                raw_sections.append(
                    RawSection(
                        heading=current_heading,
                        page=None,
                        text="\n".join(current_lines),
                    )
                )
                current_lines = []
            current_heading = md_match.group(1).strip()
        elif caps_match and len(stripped) < 80:
            if current_lines:
                raw_sections.append(
                    RawSection(
                        heading=current_heading,
                        page=None,
                        text="\n".join(current_lines),
                    )
                )
                current_lines = []
            current_heading = stripped
        else:
            if stripped:
                current_lines.append(stripped)

    if current_lines:
        raw_sections.append(
            RawSection(
                heading=current_heading,
                page=None,
                text="\n".join(current_lines),
            )
        )

    sections, plain_text = finalize_sections(raw_sections)
    warnings = build_warnings(plain_text, source_type="txt")

    return ExtractionResult(
        source_type="txt",
        total_chars=len(plain_text),
        total_pages=None,
        sections=sections,
        plain_text=plain_text,
        warnings=warnings,
        quality_ok=is_quality_ok(warnings),
    )
