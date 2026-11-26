"""DOCX text extraction using python-docx.

Preserves heading hierarchy, paragraph grouping, and table content in document order.
"""

from __future__ import annotations

import io
from collections.abc import Iterator

from docx import Document
from docx.document import Document as DocxDocument
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.schemas.document import ExtractionResult, ExtractionWarning
from app.services.extraction.utils import (
    RawSection,
    build_warnings,
    finalize_sections,
    is_quality_ok,
)

_HEADING_STYLES = {"heading", "title", "subtitle"}


def _is_heading(paragraph: Paragraph) -> bool:
    style_name = (paragraph.style.name or "").lower() if paragraph.style else ""
    return any(style_name.startswith(h) for h in _HEADING_STYLES)


def _iter_block_items(doc: DocxDocument) -> Iterator[Paragraph | Table]:
    """Yield paragraphs and tables from the document body in reading order."""
    body = doc.element.body
    for child in body.iterchildren():
        if isinstance(child, CT_P):
            yield Paragraph(child, doc)
        elif isinstance(child, CT_Tbl):
            yield Table(child, doc)


def _extract_table_lines(table: Table) -> list[str]:
    """Convert a DOCX table into normalized row lines, deduplicating merged cells."""
    lines: list[str] = []
    for row in table.rows:
        seen_tcs: set[int] = set()
        cell_texts: list[str] = []
        for cell in row.cells:
            tc_id = id(cell._tc)
            if tc_id in seen_tcs:
                continue
            seen_tcs.add(tc_id)
            normalized = " ".join(part.strip() for part in cell.text.splitlines() if part.strip())
            if normalized:
                cell_texts.append(normalized)
        if cell_texts:
            lines.append(" | ".join(cell_texts))
    return lines


def extract_docx(data: bytes) -> ExtractionResult:
    """Extract text, headings, and tables from a DOCX byte payload in document order."""
    try:
        doc = Document(io.BytesIO(data))
    except Exception as exc:
        return ExtractionResult(
            source_type="docx",
            total_chars=0,
            total_pages=None,
            sections=[],
            plain_text="",
            warnings=[
                ExtractionWarning(
                    code="DOCX_OPEN_ERROR",
                    message=f"Could not open DOCX: {exc}",
                    severity="error",
                )
            ],
            quality_ok=False,
        )

    raw_sections: list[RawSection] = []
    current_heading: str | None = None
    current_lines: list[str] = []

    for item in _iter_block_items(doc):
        if isinstance(item, Paragraph):
            text = item.text.strip()
            if not text:
                continue
            if _is_heading(item):
                if current_lines:
                    raw_sections.append(
                        RawSection(
                            heading=current_heading,
                            page=None,
                            text="\n".join(current_lines),
                        )
                    )
                    current_lines = []
                current_heading = text
            else:
                current_lines.append(text)
        else:
            table_lines = _extract_table_lines(item)
            current_lines.extend(table_lines)

    if current_lines:
        raw_sections.append(
            RawSection(
                heading=current_heading,
                page=None,
                text="\n".join(current_lines),
            )
        )

    sections, plain_text = finalize_sections(raw_sections)
    warnings = build_warnings(plain_text, source_type="docx")

    return ExtractionResult(
        source_type="docx",
        total_chars=len(plain_text),
        total_pages=None,
        sections=sections,
        plain_text=plain_text,
        warnings=warnings,
        quality_ok=is_quality_ok(warnings),
    )
