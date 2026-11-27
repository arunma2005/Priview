"""Shared extraction utilities.

Text normalization
------------------
All text that enters ``finalize_sections`` is first passed through
``normalize_text``, which:

1. Applies Unicode NFKC normalization (resolves ligatures such as ﬁ→fi,
   ﬂ→fl, normalises typographic quotes, etc.).
2. Joins conservative hyphen-break sequences: a trailing hyphen at the end
   of a line followed by a lowercase letter on the next line is assumed to be
   a word-wrap artefact and is joined without the hyphen.  Legitimate
   hyphenated words (e.g. "data-driven") are NOT joined because the hyphen
   there is *not* followed by a newline.

The normalization is applied before section offsets are computed so the
invariant ``plain_text[section.start_offset:section.end_offset] == block``
always holds.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from app.schemas.document import DocumentSection, ExtractionWarning

# Minimum non-whitespace characters for extraction to be considered useful
MIN_USEFUL_CHARS = 200

# If >60% of content is non-ASCII, warn about likely encoding or scan issues
MAX_NON_ASCII_RATIO = 0.6

# Conservative hyphen-break pattern:
#   - preceded by at least 2 ASCII letters (avoids "e-\nmail", "2024-\n2025")
#   - a hyphen immediately at end of line (before \n or \r\n)
#   - followed by at least 2 lowercase letters on the next line
# This avoids joining "data-\nDriven" (capital after break = intentional),
# single-letter prefixes, or inline legitimate hyphenated words like "data-driven".
_HYPHEN_BREAK_RE = re.compile(r"([A-Za-z]{2,})-\r?\n([a-z]{2,})")

# Common compound-word prefixes that legitimately take a hyphen even when
# wrapped across a line break (e.g. "well-\nknown" -> "well-known", not "wellknown").
_COMPOUND_HYPHEN_PREFIXES: frozenset[str] = frozenset(
    {
        "anti",
        "built",
        "co",
        "cross",
        "end",
        "first",
        "full",
        "high",
        "long",
        "low",
        "multi",
        "non",
        "open",
        "opt",
        "part",
        "post",
        "pre",
        "re",
        "read",
        "real",
        "second",
        "self",
        "short",
        "sub",
        "third",
        "two",
        "up",
        "user",
        "well",
    }
)


def _replace_hyphen_break(match: re.Match[str]) -> str:
    prefix, suffix = match.group(1), match.group(2)
    if prefix.lower() in _COMPOUND_HYPHEN_PREFIXES:
        return f"{prefix}-{suffix}"
    return f"{prefix}{suffix}"


@dataclass(frozen=True)
class RawSection:
    """Intermediate extracted section before offset normalization."""

    heading: str | None
    page: int | None
    text: str


# ── Text normalization ────────────────────────────────────────────────────────


def normalize_text(text: str) -> str:
    """Apply NFKC Unicode normalization and join conservative hyphen-breaks.

    This must be called on all text *before* computing character offsets so
    that offsets in ``plain_text`` remain valid.

    >>> normalize_text("ﬁrst-\\nrate policy")  # ligature + hyphen-break
    'first-rate policy'
    >>> normalize_text("data-driven approach")  # legitimate hyphen – unchanged
    'data-driven approach'
    >>> normalize_text("well-\\nKnown")  # capital after break – unchanged
    'well-\\nKnown'
    """
    # 1. NFKC: resolves ligatures (ﬁ→fi, ﬂ→fl), normalises composed chars
    text = unicodedata.normalize("NFKC", text)
    # 2. Remove soft hyphens (U+00AD) which are invisible but corrupt offsets
    text = text.replace("\u00ad", "")
    # 3. Join hyphen-break sequences (word-wrap artefacts only)
    text = _HYPHEN_BREAK_RE.sub(_replace_hyphen_break, text)
    return text


# ── Warning helpers ───────────────────────────────────────────────────────────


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
    if re.search(r"([^\s.])\1{15,}", stripped):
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


# ── Section finalization ──────────────────────────────────────────────────────


def finalize_sections(raw_sections: list[RawSection]) -> tuple[list[DocumentSection], str]:
    """Normalize sections, build plain_text, and assign stable IDs and exact char offsets.

    Normalization (NFKC + hyphen-break joining) is applied to each section's
    heading and body text *before* offsets are computed.  This guarantees the
    invariant:

        plain_text[section.start_offset : section.end_offset]
        == f"{heading}\\n\\n{text}" if heading else text

    for every returned section.
    """
    sections: list[DocumentSection] = []
    blocks: list[str] = []
    cursor = 0
    separator = "\n\n"

    for raw in raw_sections:
        # Apply normalization before stripping so NFKC resolves edge cases first
        heading_raw = normalize_text(raw.heading) if raw.heading else ""
        heading = heading_raw.strip() or None

        text = normalize_text(raw.text).strip()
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
