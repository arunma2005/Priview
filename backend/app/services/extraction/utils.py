"""Shared extraction utilities."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.schemas.document import DocumentSection, ExtractionWarning

# Minimum non-whitespace characters for extraction to be considered useful
MIN_USEFUL_CHARS = 200

# If >60% of content is non-ASCII, warn about likely encoding or scan issues
MAX_NON_ASCII_RATIO = 0.6


@dataclass(frozen=True)
class RawSection:
    """Intermediate extracted section before offset normalization."""

    heading: str | None
    page: int | None
    text: str


def build_warnings(
    plain_text: str,
    *,
    source_type: str,
    extra: list[ExtractionWarning] | None = None,
) -> list[ExtractionWarning]:
    """Derive quality warnings from extracted plain text."""
    warnings: list[ExtractionWarning] = list(extra or [])
    stripped = plain_text.strip()

    if not stripped:
        warnings.append(
            ExtractionWarning(
                code="EMPTY_EXTRACTION",
                message="No text could be extracted from this document.",
                severity="error",
            )
        )
        return warnings

    if len(stripped) < MIN_USEFUL_CHARS:
        warnings.append(
            ExtractionWarning(
                code="VERY_SHORT_EXTRACTION",
                message=(
                    f"Only {len(stripped)} characters were extracted. "
                    "The document may be nearly empty or predominantly image-based."
                ),
                severity="warning",
            )
        )

    non_ascii = sum(1 for c in stripped if ord(c) > 127)
    ratio = non_ascii / max(len(stripped), 1)
    if ratio > MAX_NON_ASCII_RATIO:
        warnings.append(
            ExtractionWarning(
                code="HIGH_NON_ASCII_RATIO",
                message=(
                    f"{ratio:.0%} of characters are non-ASCII. "
                    "The document may use an unsupported encoding."
                ),
                severity="warning",
            )
        )

    # Detect garbled/repeated characters typical of failed PDF extraction
    if re.search(r"(.)\1{15,}", stripped):
        warnings.append(
            ExtractionWarning(
                code="REPEATED_CHARACTERS",
                message="Long runs of repeated characters detected. Extraction may be garbled.",
                severity="warning",
            )
        )

    return warnings


def is_quality_ok(warnings: list[ExtractionWarning]) -> bool:
    """Return False if any error-severity warning is present."""
    return not any(w.severity == "error" for w in warnings)


def finalize_sections(raw_sections: list[RawSection]) -> tuple[list[DocumentSection], str]:
    """Normalize sections, build plain_text, and assign stable IDs and exact char offsets.

    Each section's [start_offset:end_offset] slice in the returned plain_text equals
    `f"{section.heading}\\n\\n{section.text}"` when heading is present, or `section.text`
    when heading is None.
    """
    sections: list[DocumentSection] = []
    blocks: list[str] = []
    cursor = 0
    separator = "\n\n"

    for raw in raw_sections:
        heading = raw.heading.strip() if raw.heading and raw.heading.strip() else None
        text = raw.text.strip()
        if not text:
            continue

        block = f"{heading}{separator}{text}" if heading else text
        if blocks:
            cursor += len(separator)

        start_offset = cursor
        end_offset = start_offset + len(block)
        cursor = end_offset

        section_id = f"sec-{len(sections) + 1:04d}"
        sections.append(
            DocumentSection(
                section_id=section_id,
                heading=heading,
                page=raw.page,
                start_offset=start_offset,
                end_offset=end_offset,
                text=text,
            )
        )
        blocks.append(block)

    return sections, separator.join(blocks)


def sections_to_plain(sections: list[DocumentSection]) -> str:
    """Flatten sections into a single plain-text string."""
    parts: list[str] = []
    for s in sections:
        if s.heading:
            parts.append(s.heading)
        parts.append(s.text)
    return "\n\n".join(p.strip() for p in parts if p.strip())
