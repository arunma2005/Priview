"""PDF text extraction using PyMuPDF.

No OCR is performed. Password-protected PDFs are rejected clearly without
attempting to bypass encryption.

Page quality is assessed using a composite of signals:
  1. printable_chars – meaningful (non-whitespace) chars extracted
  2. text_ratio      – printable chars / total char count
  3. corrupt_ratio   – replacement/control chars / printable chars
  4. alnum_ratio     – alphanumeric chars / printable chars
  5. has_image_blocks / has_drawings – raster images vs vector graphics (charts/logos)

Pages are classified as:
  - "ok"             – enough clean selectable text found
  - "image_no_text"  – raster images present with insufficient selectable text
  - "visual_no_text" – vector graphics/charts/logos present with insufficient selectable text
  - "blank"          – no text blocks, no raster images, and no vector drawings
  - "suspicious"     – some text found but below the quality threshold or corrupted;
                       content is *preserved* (not discarded) and flagged

The SCANNED_PDF_NO_OCR error is raised only when every page lacks usable text
and at least one page has visual/image content (without claiming vector-only
pages are definitely scanned). Confirmed blank PDFs report BLANK_PDF +
EMPTY_EXTRACTION instead. A "suspicious" page whose text may be short or
noisy is included in extraction with a per-page detail entry.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass
from typing import Literal

import pymupdf

from app.schemas.document import ExtractionResult, ExtractionWarning
from app.services.extraction.utils import (
    RawSection,
    build_warnings,
    finalize_sections,
    is_quality_ok,
)

# ── Page quality thresholds ───────────────────────────────────────────────────

# Fraction of non-whitespace chars in the extracted text that the page must
# reach to be considered "ok" without further scrutiny.
_MIN_TEXT_RATIO: float = 0.30

# Absolute count of non-whitespace chars below which a page is never "ok"
# on its own even if the ratio is high (catches single-word or header pages).
_MIN_PRINTABLE_CHARS: int = 15

# If a page has fewer printable chars than this AND has image blocks, classify
# it as "likely_scanned" rather than "suspicious".
_SCANNED_PRINTABLE_THRESHOLD: int = 8

# If more than 15% of printable characters are replacement/control chars, flag page.
_MAX_CORRUPT_CHAR_RATIO: float = 0.15

# If fewer than 30% of printable characters on a text-bearing page are alphanumeric,
# flag as suspicious (often indicates broken font encoding / symbol-only noise).
_MIN_ALNUM_RATIO: float = 0.30

# ── Heading detection ─────────────────────────────────────────────────────────

# Minimum number of body spans on a page before we trust the page's computed
# median font size for heading detection; below this we fall back to the
# absolute threshold.
_MIN_BODY_SPANS_FOR_MEDIAN: int = 2

# Absolute fallback heading size when median cannot be computed.
_FALLBACK_HEADING_SIZE: float = 13.0

# A span must exceed the body median by at least this factor to be a heading.
_HEADING_SIZE_FACTOR: float = 1.15

# Hard ceiling on heading line length (in characters).
_HEADING_MAX_LEN: int = 120
_BOLD_HEADING_MAX_LEN: int = 90

# Caption prefixes (e.g. "Figure 1: ...", "Table 2 - ...") that should not be
# promoted to section headings when they are at or below body font size.
_CAPTION_PREFIX_RE = re.compile(r"^(?:figure|fig\.|table|chart|image|diagram)\s+\d+\b", re.IGNORECASE)


# ── Internal data types ───────────────────────────────────────────────────────

PageStatus = Literal["ok", "image_no_text", "visual_no_text", "blank", "suspicious"]


@dataclass
class _PageAnalysis:
    """Quality analysis result for a single PDF page."""

    page_number: int  # 1-based
    status: PageStatus
    printable_chars: int
    text_ratio: float
    has_image_blocks: bool
    has_drawings: bool
    sections: list[RawSection]


# ── Public entry point ────────────────────────────────────────────────────────


def extract_pdf(data: bytes) -> ExtractionResult:
    """Extract text and structure from a PDF byte payload."""
    extra_warnings: list[ExtractionWarning] = []

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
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

        page_analyses: list[_PageAnalysis] = []

        for page_num in range(total_pages):
            page = doc[page_num]
            blocks = page.get_text(
                "dict",
                flags=pymupdf.TEXT_PRESERVE_WHITESPACE,
            )["blocks"]
            has_drawings = bool(page.get_drawings())
            has_embedded_images = bool(page.get_images())
            analysis = _analyse_page(
                blocks,
                page_number=page_num + 1,
                has_embedded_images=has_embedded_images,
                has_drawings=has_drawings,
            )
            page_analyses.append(analysis)

    finally:
        doc.close()

    # ── Classify pages and build warnings ────────────────────────────────────

    unreadable_visual_pages: list[_PageAnalysis] = [
        a for a in page_analyses if a.status in ("image_no_text", "visual_no_text")
    ]
    image_only_pages: list[_PageAnalysis] = [
        a for a in page_analyses if a.status == "image_no_text"
    ]
    blank_pages: list[_PageAnalysis] = [
        a for a in page_analyses if a.status == "blank"
    ]
    suspicious_pages: list[_PageAnalysis] = [
        a for a in page_analyses if a.status == "suspicious"
    ]

    if len(blank_pages) == total_pages:
        extra_warnings.append(
            ExtractionWarning(
                code="BLANK_PDF",
                message=(
                    f"All {total_pages} page(s) in this PDF are blank "
                    "(no selectable text, images, or vector graphics)."
                ),
                severity="warning",
            )
        )
    elif len(unreadable_visual_pages) + len(blank_pages) == total_pages:
        if image_only_pages:
            msg = (
                "No selectable text was found in this PDF. Pages contain embedded "
                "images (possibly scanned) and OCR is not available. "
                "Please provide a text-based PDF or paste the text directly."
            )
        else:
            msg = (
                "No selectable text was found in this PDF. Pages contain only "
                "vector graphics, charts, or unselectable content (OCR is not available). "
                "Please provide a text-based PDF or paste the text directly."
            )
        extra_warnings.append(
            ExtractionWarning(
                code="SCANNED_PDF_NO_OCR",
                message=msg,
                severity="error",
            )
        )
    else:
        if unreadable_visual_pages:
            detail_items = [
                {
                    "page": a.page_number,
                    "status": a.status,
                    "printable_chars": a.printable_chars,
                    "has_images": a.has_image_blocks,
                    "has_drawings": a.has_drawings,
                }
                for a in unreadable_visual_pages
            ]
            page_nums = [a.page_number for a in unreadable_visual_pages]
            extra_warnings.append(
                ExtractionWarning(
                    code="PARTIAL_SCANNED_PAGES",
                    message=(
                        f"Pages {page_nums} had insufficient selectable text "
                        "and contain visual/image content (skipped; OCR not available). "
                        f"Per-page detail: {detail_items}"
                    ),
                    severity="warning",
                )
            )
        if blank_pages:
            b_nums = [a.page_number for a in blank_pages]
            extra_warnings.append(
                ExtractionWarning(
                    code="BLANK_PAGES",
                    message=f"Pages {b_nums} are blank (no text or visual content).",
                    severity="info",
                )
            )

    if suspicious_pages:
        s_nums = [a.page_number for a in suspicious_pages]
        s_detail = [
            {
                "page": a.page_number,
                "printable_chars": a.printable_chars,
                "text_ratio": round(a.text_ratio, 3),
            }
            for a in suspicious_pages
        ]
        extra_warnings.append(
            ExtractionWarning(
                code="LOW_QUALITY_PAGES",
                message=(
                    f"Pages {s_nums} produced very little text. "
                    "They may contain mostly images or use an unusual layout. "
                    f"Detail: {s_detail}"
                ),
                severity="info",
            )
        )

    # ── Collect sections from ok + suspicious pages (never discard suspicious) ─

    raw_sections: list[RawSection] = []
    for analysis in page_analyses:
        if analysis.status in ("ok", "suspicious"):
            raw_sections.extend(analysis.sections)
        # "blank" and "likely_scanned" pages contribute nothing

    sections, plain_text = finalize_sections(raw_sections)
    warnings = build_warnings(plain_text, source_type="pdf", extra=extra_warnings)

    return ExtractionResult(
        source_type="pdf",
        total_chars=len(plain_text),
        total_pages=total_pages,
        sections=sections,
        plain_text=plain_text,
        warnings=warnings,
        quality_ok=is_quality_ok(warnings),
    )


# ── Page-level analysis ───────────────────────────────────────────────────────


def _analyse_page(
    blocks: list[dict],
    *,
    page_number: int,
    has_embedded_images: bool = False,
    has_drawings: bool = False,
) -> _PageAnalysis:
    """
    Assess one PDF page's extraction quality and return a _PageAnalysis.

    The heading heuristic uses a *relative* threshold: a span must be at least
    _HEADING_SIZE_FACTOR × (median body font size on this page) to be a heading.
    When fewer than _MIN_BODY_SPANS_FOR_MEDIAN spans exist, the absolute
    _FALLBACK_HEADING_SIZE is used instead.
    """
    has_image_blocks = any(b.get("type") == 1 for b in blocks) or has_embedded_images
    text_blocks = [b for b in blocks if b.get("type") == 0]

    if not text_blocks and not has_image_blocks and not has_drawings:
        return _PageAnalysis(
            page_number=page_number,
            status="blank",
            printable_chars=0,
            text_ratio=0.0,
            has_image_blocks=False,
            has_drawings=False,
            sections=[],
        )

    # ── Compute page-level median body font size ──────────────────────────────
    # Weight each non-bold span by character count (in buckets of ~10 chars) so
    # short footnotes/captions in another font family do not skew the body size.
    weighted_body_sizes: list[float] = []
    distinct_body_spans = 0
    for block in text_blocks:
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                raw = span.get("text", "").strip()
                if len(raw) < 6:
                    continue
                is_bold = bool(span.get("flags", 0) & 16)
                size = round(float(span.get("size", 0.0)), 1)
                if not is_bold and size > 0 and len(raw) >= 10:
                    distinct_body_spans += 1
                    weight = max(1, min(10, len(raw) // 10))
                    weighted_body_sizes.extend([size] * weight)

    if distinct_body_spans >= _MIN_BODY_SPANS_FOR_MEDIAN and weighted_body_sizes:
        median_body_size: float | None = statistics.median(weighted_body_sizes)
        heading_threshold = median_body_size * _HEADING_SIZE_FACTOR
    else:
        median_body_size = None
        heading_threshold = _FALLBACK_HEADING_SIZE

    # ── Extract sections with relative heading detection ──────────────────────

    sections = _blocks_to_raw_sections(
        text_blocks,
        page_number=page_number,
        heading_threshold=heading_threshold,
        median_body_size=median_body_size,
    )

    # ── Quality signals ───────────────────────────────────────────────────────

    all_text = "".join(s.text for s in sections)
    total_chars = len(all_text)
    printable_chars = sum(1 for c in all_text if not c.isspace())
    corrupt_chars = sum(
        1 for c in all_text if c == "\ufffd" or (ord(c) < 32 and c not in "\n\r\t")
    )
    alnum_chars = sum(1 for c in all_text if c.isalnum())

    if total_chars > 0:
        text_ratio = printable_chars / total_chars
    else:
        text_ratio = 0.0

    corrupt_ratio = (corrupt_chars / printable_chars) if printable_chars > 0 else 0.0
    alnum_ratio = (alnum_chars / printable_chars) if printable_chars > 0 else 0.0

    # Classify page
    if printable_chars == 0:
        if has_image_blocks:
            status: PageStatus = "image_no_text"
        elif has_drawings:
            status = "visual_no_text"
        else:
            status = "blank"
    elif printable_chars < _SCANNED_PRINTABLE_THRESHOLD and has_image_blocks:
        # Tiny text + raster images → insufficient selectable text on image page
        status = "image_no_text"
    elif printable_chars < _SCANNED_PRINTABLE_THRESHOLD and has_drawings:
        # Tiny text + vector drawings (e.g. chart labels only) → visual page
        status = "visual_no_text"
    elif (
        printable_chars < _MIN_PRINTABLE_CHARS
        or text_ratio < _MIN_TEXT_RATIO
        or corrupt_ratio > _MAX_CORRUPT_CHAR_RATIO
        or alnum_ratio < _MIN_ALNUM_RATIO
    ):
        # Some text but below quality bar or corrupted → preserve content, flag as suspicious
        status = "suspicious"
    else:
        status = "ok"

    return _PageAnalysis(
        page_number=page_number,
        status=status,
        printable_chars=printable_chars,
        text_ratio=text_ratio,
        has_image_blocks=has_image_blocks,
        has_drawings=has_drawings,
        sections=sections,
    )


# ── Block → RawSection conversion ────────────────────────────────────────────


def _looks_like_heading(
    line_text: str,
    *,
    max_size: float,
    is_bold: bool,
    heading_threshold: float,
    median_body_size: float | None,
) -> bool:
    """Determine whether a line is a structural heading rather than bold body or caption."""
    if len(line_text) >= _HEADING_MAX_LEN:
        return False

    larger_than_body = max_size >= heading_threshold
    if larger_than_body:
        # Even large-font captions like "Figure 1: ..." with trailing periods are rare,
        # but allow larger-font headings freely up to _HEADING_MAX_LEN.
        return True

    if not is_bold:
        return False

    # Bold-at-body-size: guard against bold captions, footnotes, and bold body sentences.
    if len(line_text) > _BOLD_HEADING_MAX_LEN:
        return False
    if median_body_size is not None and max_size < median_body_size * 0.95:
        # Smaller than body font size (typical of figure/table captions or footnotes)
        return False
    if line_text.endswith((".", ",", ";")):
        # Complete sentences / clauses in bold body text end with sentence punctuation
        return False
    if _CAPTION_PREFIX_RE.match(line_text):
        return False

    return True


def _blocks_to_raw_sections(
    text_blocks: list[dict],
    *,
    page_number: int,
    heading_threshold: float,
    median_body_size: float | None = None,
) -> list[RawSection]:
    """Convert PyMuPDF text blocks to RawSection list.

    Uses the caller-supplied *heading_threshold* (derived from the page's
    median body font size) rather than a hard-coded absolute size.
    """
    sections: list[RawSection] = []
    current_heading: str | None = None
    current_lines: list[str] = []

    for block in text_blocks:
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            if not spans:
                continue

            line_text = "".join(s.get("text", "") for s in spans).strip()
            if not line_text:
                continue

            max_size = max(s.get("size", 0) for s in spans)
            is_bold = any(s.get("flags", 0) & 16 for s in spans)

            if _looks_like_heading(
                line_text,
                max_size=max_size,
                is_bold=is_bold,
                heading_threshold=heading_threshold,
                median_body_size=median_body_size,
            ):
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
