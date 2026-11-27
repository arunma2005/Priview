"""M1.2 regression tests: page quality, normalization, heading detection, offsets.

These tests extend the M1/M1.1 suite without replacing it.  They are grouped
into a separate file to keep concerns separated.
"""

from __future__ import annotations

import io
import unicodedata

import pymupdf
import pytest

from app.services.extraction.pdf import (
    _FALLBACK_HEADING_SIZE,
    _HEADING_SIZE_FACTOR,
    _MIN_PRINTABLE_CHARS,
    _MIN_TEXT_RATIO,
    _SCANNED_PRINTABLE_THRESHOLD,
    _analyse_page,
)
from app.services.extraction.pdf import extract_pdf
from app.services.extraction.utils import finalize_sections, normalize_text, RawSection


# ── Helpers ───────────────────────────────────────────────────────────────────


def _pdf_with_text(text: str, fontsize: float = 11.0) -> bytes:
    """Single-page PDF with selectable text at the given font size."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 100), text, fontsize=fontsize)
    return doc.tobytes()


def _pdf_blank_page() -> bytes:
    """Single completely blank page (no text, no images)."""
    doc = pymupdf.open()
    doc.new_page()
    return doc.tobytes()


def _pdf_image_only_page() -> bytes:
    """Single page containing only a drawn rectangle (simulates scanned image)."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.draw_rect(pymupdf.Rect(50, 50, 400, 600), color=(0.8, 0.8, 0.8), fill=(0.9, 0.9, 0.9))
    return doc.tobytes()


def _pdf_tiny_text_with_image(text: str = "Hi") -> bytes:
    """Page with a tiny amount of text AND an image block – likely_scanned scenario."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.draw_rect(pymupdf.Rect(50, 50, 400, 500), color=(0, 0, 0))
    page.insert_text((50, 550), text, fontsize=10)
    return doc.tobytes()


def _pdf_two_pages(text1: str, text2: str) -> bytes:
    """Two-page PDF, each with its own text."""
    doc = pymupdf.open()
    for text in (text1, text2):
        page = doc.new_page()
        page.insert_text((50, 100), text, fontsize=11)
    return doc.tobytes()


def _pdf_mixed(good_text: str) -> bytes:
    """Page 1: good text. Page 2: blank. Page 3: image-only."""
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text((50, 100), good_text, fontsize=11)
    doc.new_page()  # blank
    p3 = doc.new_page()
    p3.draw_rect(pymupdf.Rect(50, 50, 400, 600), color=(0, 0, 0))
    return doc.tobytes()


def _make_blocks_for_text(text: str, size: float = 11.0, bold: bool = False) -> list[dict]:
    """Minimal PyMuPDF-style block dict for unit-testing _analyse_page."""
    flags = 16 if bold else 0
    return [
        {
            "type": 0,
            "lines": [
                {
                    "spans": [
                        {"text": text, "size": size, "flags": flags}
                    ]
                }
            ],
        }
    ]


# ── normalize_text unit tests ─────────────────────────────────────────────────


class TestNormalizeText:
    def test_nfkc_ligature_fi(self):
        result = normalize_text("\ufb01rst")  # ﬁrst
        assert result == "first"

    def test_nfkc_ligature_fl(self):
        result = normalize_text("\ufb02oor")  # ﬂoor
        assert result == "floor"

    def test_soft_hyphen_removed(self):
        result = normalize_text("data\u00addriven")
        assert "\u00ad" not in result
        assert result == "datadriven"

    def test_hyphen_break_lowercase_joined(self):
        # "infor-\nmation" → "information"
        result = normalize_text("infor-\nmation")
        assert result == "information"

    def test_hyphen_break_uppercase_not_joined(self):
        # "well-\nKnown" – capital → not a word-wrap artefact
        result = normalize_text("well-\nKnown")
        assert result == "well-\nKnown"

    def test_legitimate_hyphen_unchanged(self):
        # "data-driven" has no newline → unchanged
        result = normalize_text("data-driven approach")
        assert result == "data-driven approach"

    def test_multiple_ligatures_in_sentence(self):
        result = normalize_text("\ufb01rst \ufb02oor plan")
        assert result == "first floor plan"

    def test_already_ascii_unchanged(self):
        s = "Hello, world. 123"
        assert normalize_text(s) == s

    def test_empty_string(self):
        assert normalize_text("") == ""

    def test_multiple_hyphen_breaks(self):
        text = "infor-\nmation col-\nlection"
        result = normalize_text(text)
        assert result == "information collection"

    def test_single_letter_prefix_not_joined(self):
        # e-\nmail should not be collapsed into email
        assert normalize_text("e-\nmail") == "e-\nmail"

    def test_compound_hyphen_break_preserves_hyphen(self):
        # Legitimate compound words wrapped across a line must keep their hyphen
        assert normalize_text("well-\nknown") == "well-known"
        assert normalize_text("third-\nparty") == "third-party"
        assert normalize_text("non-\npersonal") == "non-personal"

    def test_legitimate_inline_compounds_unchanged(self):
        text = "We use a data-driven, up-to-date opt-out mechanism for third-party sharing."
        assert normalize_text(text) == text


# ── finalize_sections offset invariant ───────────────────────────────────────


class TestFinalizeOffsets:
    def _assert_offsets(self, raw_sections: list[RawSection]) -> None:
        """Check the offset invariant for every section."""
        sections, plain_text = finalize_sections(raw_sections)
        for sec in sections:
            expected = (
                f"{sec.heading}\n\n{sec.text}" if sec.heading else sec.text
            )
            actual_slice = plain_text[sec.start_offset : sec.end_offset]
            assert actual_slice == expected, (
                f"Offset mismatch for {sec.section_id}: "
                f"expected {expected!r}, got {actual_slice!r}"
            )

    def test_simple_section_no_heading(self):
        self._assert_offsets([RawSection(heading=None, page=1, text="Hello world")])

    def test_section_with_heading(self):
        self._assert_offsets([
            RawSection(heading="Introduction", page=1, text="This is the intro.")
        ])

    def test_multiple_sections(self):
        self._assert_offsets([
            RawSection(heading="Sec A", page=1, text="Body A"),
            RawSection(heading=None, page=1, text="Body B"),
            RawSection(heading="Sec C", page=2, text="Body C"),
        ])

    def test_ligature_in_text_normalized_before_offset(self):
        """NFKC normalization must happen before offsets are assigned."""
        raw = [RawSection(heading=None, page=1, text="\ufb01rst policy clause")]
        sections, plain_text = finalize_sections(raw)
        assert "ﬁ" not in plain_text
        assert "first" in plain_text
        self._assert_offsets(raw)

    def test_hyphen_break_in_text_joined_before_offset(self):
        raw = [RawSection(heading=None, page=1, text="infor-\nmation col-\nlection policy")]
        sections, plain_text = finalize_sections(raw)
        assert "infor-\nmation" not in plain_text
        assert "information" in plain_text
        self._assert_offsets(raw)

    def test_soft_hyphen_removed_before_offset(self):
        raw = [RawSection(heading=None, page=1, text="data\u00addriven policy")]
        sections, plain_text = finalize_sections(raw)
        assert "\u00ad" not in plain_text
        self._assert_offsets(raw)

    def test_empty_raw_sections_produce_empty_result(self):
        sections, plain_text = finalize_sections([])
        assert sections == []
        assert plain_text == ""

    def test_whitespace_only_text_skipped(self):
        raw = [
            RawSection(heading=None, page=1, text="   \n  "),
            RawSection(heading="Real", page=1, text="Real content here"),
        ]
        sections, plain_text = finalize_sections(raw)
        assert len(sections) == 1
        assert sections[0].heading == "Real"


# ── Page quality detection unit tests ────────────────────────────────────────


class TestPageQualityDetection:
    def test_blank_page_no_blocks(self):
        analysis = _analyse_page([], page_number=1)
        assert analysis.status == "blank"
        assert analysis.printable_chars == 0
        assert analysis.sections == []

    def test_image_only_page_is_image_no_text(self):
        # Only image block, no text blocks
        blocks = [{"type": 1, "bbox": [0, 0, 400, 600]}]
        analysis = _analyse_page(blocks, page_number=1)
        assert analysis.status == "image_no_text"
        assert analysis.has_image_blocks is True

    def test_vector_drawing_only_page_is_visual_no_text_not_scanned(self):
        # Vector drawings/charts/logos without text must not be classified as image/scanned
        analysis = _analyse_page([], page_number=1, has_drawings=True)
        assert analysis.status == "visual_no_text"
        assert analysis.has_drawings is True
        assert analysis.has_image_blocks is False

    def test_good_text_page_is_ok(self):
        text = "We collect your name, email address, and device identifiers."
        blocks = _make_blocks_for_text(text, size=11.0)
        analysis = _analyse_page(blocks, page_number=1)
        assert analysis.status == "ok"
        assert analysis.printable_chars > _MIN_PRINTABLE_CHARS

    def test_tiny_text_with_image_is_image_no_text(self):
        # < _SCANNED_PRINTABLE_THRESHOLD chars + image block → image_no_text
        blocks = _make_blocks_for_text("Hi", size=10.0) + [{"type": 1}]
        analysis = _analyse_page(blocks, page_number=1)
        assert analysis.status == "image_no_text"

    def test_short_text_no_image_is_suspicious_not_discarded(self):
        # 10 printable chars with no image → suspicious (content preserved)
        blocks = _make_blocks_for_text("Short txt.", size=11.0)
        analysis = _analyse_page(blocks, page_number=1)
        # Should be suspicious (not blank, not likely_scanned)
        assert analysis.status == "suspicious"
        # Content must be preserved
        assert len(analysis.sections) > 0

    def test_corrupted_replacement_chars_flagged_suspicious(self):
        # >15% replacement characters (\ufffd) must flag as suspicious without discarding
        garbled = "\ufffd" * 10 + "Some readable text here."
        blocks = _make_blocks_for_text(garbled, size=11.0)
        analysis = _analyse_page(blocks, page_number=1)
        assert analysis.status == "suspicious"
        assert len(analysis.sections) > 0

    def test_symbol_only_noise_flagged_suspicious(self):
        # Low alphanumeric ratio (<30%) indicates broken font encoding
        noise = "###@@@***$$$%%%^^^&&&!!!"
        blocks = _make_blocks_for_text(noise, size=11.0)
        analysis = _analyse_page(blocks, page_number=1)
        assert analysis.status == "suspicious"
        assert len(analysis.sections) > 0

    def test_suspicious_page_content_included_in_extraction(self):
        """Short-text pages must not be silently discarded; they enter extraction."""
        # Build a 2-page PDF: page 1 is good, page 2 is short (suspicious)
        doc = pymupdf.open()
        p1 = doc.new_page()
        p1.insert_text(
            (50, 100),
            "We collect your name, email address, and usage logs to operate our service.",
            fontsize=11,
        )
        p2 = doc.new_page()
        p2.insert_text((50, 100), "Pg 2.", fontsize=11)
        pdf_bytes = doc.tobytes()
        doc.close()

        result = extract_pdf(pdf_bytes)
        # Page 2 must not raise SCANNED_PDF_NO_OCR
        codes = [w.code for w in result.warnings]
        assert "SCANNED_PDF_NO_OCR" not in codes
        # Sections from both pages must be present
        pages_present = {s.page for s in result.sections}
        assert 1 in pages_present
        assert 2 in pages_present


# ── Page quality integration tests via extract_pdf ────────────────────────────


class TestExtractPdfPageQuality:
    def test_blank_pdf_distinguished_from_scanned(self):
        result = extract_pdf(_pdf_blank_page())
        codes = [w.code for w in result.warnings]
        assert "BLANK_PDF" in codes
        assert "EMPTY_EXTRACTION" in codes
        assert "SCANNED_PDF_NO_OCR" not in codes
        assert result.quality_ok is False

    def test_vector_only_pdf_does_not_claim_scanned(self):
        """Vector-only PDF (charts/logos) emits SCANNED_PDF_NO_OCR without claiming it is scanned."""
        result = extract_pdf(_pdf_image_only_page())
        codes = [w.code for w in result.warnings]
        assert "SCANNED_PDF_NO_OCR" in codes
        scanned_w = next(w for w in result.warnings if w.code == "SCANNED_PDF_NO_OCR")
        assert "vector graphics" in scanned_w.message
        assert "appears to be entirely scanned" not in scanned_w.message
        assert result.quality_ok is False
        assert result.plain_text == ""

    def test_good_pdf_no_quality_warnings(self):
        text = "We collect your name, email, and device identifiers to deliver our service."
        result = extract_pdf(_pdf_with_text(text))
        codes = [w.code for w in result.warnings]
        assert "SCANNED_PDF_NO_OCR" not in codes
        assert "PARTIAL_SCANNED_PAGES" not in codes
        assert "BLANK_PDF" not in codes
        assert result.quality_ok is True

    def test_mixed_pdf_partial_scanned_and_blank_distinguished(self):
        """Mixed PDF: 1 good page + 1 blank + 1 image-only → PARTIAL_SCANNED_PAGES & BLANK_PAGES."""
        good_text = "We collect your email and usage logs to run our service reliably."
        result = extract_pdf(_pdf_mixed(good_text))
        codes = [w.code for w in result.warnings]
        assert "PARTIAL_SCANNED_PAGES" in codes
        assert "BLANK_PAGES" in codes
        partial_w = next(w for w in result.warnings if w.code == "PARTIAL_SCANNED_PAGES")
        assert "page" in partial_w.message
        assert "status" in partial_w.message
        assert "3" in partial_w.message  # page 3 is the image-only page
        blank_w = next(w for w in result.warnings if w.code == "BLANK_PAGES")
        assert "2" in blank_w.message  # page 2 is blank
        # Good page sections must be preserved
        assert result.plain_text != ""
        assert result.total_pages == 3

    def test_low_quality_pages_flagged_with_info_warning(self):
        """A suspicious (short-text) page triggers LOW_QUALITY_PAGES info warning."""
        doc = pymupdf.open()
        p1 = doc.new_page()
        p1.insert_text(
            (50, 100),
            "We collect your name, email address, and usage logs to operate our service.",
            fontsize=11,
        )
        p2 = doc.new_page()
        p2.insert_text((50, 100), "Pg2.", fontsize=11)
        pdf_bytes = doc.tobytes()
        doc.close()

        result = extract_pdf(pdf_bytes)
        codes = [w.code for w in result.warnings]
        # Must flag the short page
        assert "LOW_QUALITY_PAGES" in codes
        low_w = next(w for w in result.warnings if w.code == "LOW_QUALITY_PAGES")
        assert "printable_chars" in low_w.message

    def test_partial_scanned_detail_includes_per_page_info(self):
        """PARTIAL_SCANNED_PAGES message must include printable_chars and has_images per page."""
        good_text = "We collect your email and usage logs to operate the service."
        doc = pymupdf.open()
        p1 = doc.new_page()
        p1.insert_text((50, 100), good_text, fontsize=11)
        p2 = doc.new_page()
        p2.draw_rect(pymupdf.Rect(50, 50, 400, 600), color=(0, 0, 0))
        pdf_bytes = doc.tobytes()
        doc.close()

        result = extract_pdf(pdf_bytes)
        partial_w = next(
            (w for w in result.warnings if w.code == "PARTIAL_SCANNED_PAGES"), None
        )
        assert partial_w is not None
        assert "printable_chars" in partial_w.message
        assert "has_images" in partial_w.message


# ── Heading detection ─────────────────────────────────────────────────────────


class TestHeadingDetection:
    def test_large_font_detected_as_heading(self):
        """A span significantly larger than body text should be classified as a heading."""
        body_text = (
            "This is regular body text at eleven points and it is long enough "
            "to influence the median body size calculation on the page."
        )
        heading_text = "Introduction"
        # heading_size must be > body_size * _HEADING_SIZE_FACTOR
        body_size = 11.0
        heading_size = body_size * (_HEADING_SIZE_FACTOR + 0.2)  # well above threshold

        blocks = [
            {
                "type": 0,
                "lines": [{"spans": [{"text": heading_text, "size": heading_size, "flags": 0}]}],
            },
            {
                "type": 0,
                "lines": [{"spans": [{"text": body_text, "size": body_size, "flags": 0}]}],
            },
        ]
        analysis = _analyse_page(blocks, page_number=1)
        sections = analysis.sections
        assert len(sections) >= 1
        headings = [s.heading for s in sections if s.heading]
        assert any(heading_text in h for h in headings)

    def test_body_size_text_not_heading(self):
        """Body-sized non-bold text should NOT be classified as a heading."""
        body_text = (
            "This is regular body text at eleven points and it is long enough "
            "to influence the median body size calculation on the page."
        )
        blocks = [
            {
                "type": 0,
                "lines": [{"spans": [{"text": body_text, "size": 11.0, "flags": 0}]}],
            }
        ]
        analysis = _analyse_page(blocks, page_number=1)
        for section in analysis.sections:
            assert section.heading is None or section.heading != body_text

    def test_bold_text_detected_as_heading_regardless_of_size(self):
        """Bold flag should still trigger heading detection even at body size."""
        bold_heading = "Bold Heading"
        body = "Some longer body text that is not bold and contains more content."
        blocks = [
            {
                "type": 0,
                "lines": [{"spans": [{"text": bold_heading, "size": 11.0, "flags": 16}]}],
            },
            {
                "type": 0,
                "lines": [{"spans": [{"text": body, "size": 11.0, "flags": 0}]}],
            },
        ]
        analysis = _analyse_page(blocks, page_number=1)
        headings = [s.heading for s in analysis.sections if s.heading]
        assert any(bold_heading in h for h in headings)

    def test_long_line_not_heading_even_if_large(self):
        """A very long line must not be classified as a heading."""
        long_line = "A" * 200  # > _HEADING_MAX_LEN
        blocks = [
            {
                "type": 0,
                "lines": [{"spans": [{"text": long_line, "size": 18.0, "flags": 0}]}],
            }
        ]
        analysis = _analyse_page(blocks, page_number=1)
        for section in analysis.sections:
            assert section.heading is None

    def test_bold_body_sentence_not_heading(self):
        """A bold body sentence ending in a period must not be promoted to a heading."""
        bold_sentence = "We never sell your personal data to third parties."
        body = "Additional details are provided below in our retention schedule."
        blocks = [
            {"type": 0, "lines": [{"spans": [{"text": bold_sentence, "size": 11.0, "flags": 16}]}]},
            {"type": 0, "lines": [{"spans": [{"text": body, "size": 11.0, "flags": 0}]}]},
        ]
        analysis = _analyse_page(blocks, page_number=1)
        headings = [s.heading for s in analysis.sections if s.heading]
        assert bold_sentence not in headings

    def test_bold_caption_not_heading(self):
        """Figure/table captions and smaller bold text must not become section headings."""
        caption1 = "Figure 1: Data flow overview"
        caption2 = "Small bold footnote"
        body1 = "This paragraph describes our standard data collection practices in detail."
        body2 = "Another long body paragraph at eleven points to anchor the median body size."
        blocks = [
            {"type": 0, "lines": [{"spans": [{"text": body1, "size": 11.0, "flags": 0}]}]},
            {"type": 0, "lines": [{"spans": [{"text": body2, "size": 11.0, "flags": 0}]}]},
            {"type": 0, "lines": [{"spans": [{"text": caption1, "size": 11.0, "flags": 16}]}]},
            {"type": 0, "lines": [{"spans": [{"text": caption2, "size": 9.0, "flags": 16}]}]},
        ]
        analysis = _analyse_page(blocks, page_number=1)
        headings = [s.heading for s in analysis.sections if s.heading]
        assert caption1 not in headings
        assert caption2 not in headings

    def test_sparse_page_relative_heading_below_fallback_size(self):
        """On a sparse page with 9pt body text, an 11pt heading (>1.15x) should be detected."""
        blocks = [
            {"type": 0, "lines": [{"spans": [{"text": "Overview", "size": 11.0, "flags": 0}]}]},
            {
                "type": 0,
                "lines": [
                    {"spans": [{"text": "First body line in nine point font.", "size": 9.0, "flags": 0}]},
                    {"spans": [{"text": "Second body line in nine point font.", "size": 9.0, "flags": 0}]},
                ],
            },
        ]
        analysis = _analyse_page(blocks, page_number=1)
        headings = [s.heading for s in analysis.sections if s.heading]
        assert "Overview" in headings


# ── Normalization integration: offsets after ligature/hyphen in real PDF ──────


class TestNormalizationIntegration:
    def test_ligature_in_pdf_text_resolved_in_plain_text(self):
        """Ligatures in extracted PDF text must be resolved in plain_text."""
        # We inject a ligature directly into a RawSection (simulating extraction)
        raw = [RawSection(heading=None, page=1, text="\ufb01rst policy clause here")]
        _, plain = finalize_sections(raw)
        assert "\ufb01" not in plain
        assert "first" in plain

    def test_hyphen_break_resolved_in_finalize(self):
        raw = [RawSection(heading=None, page=1, text="infor-\nmation col-\nlection policy")]
        _, plain = finalize_sections(raw)
        assert "information" in plain
        assert "collection" in plain
        assert "-\n" not in plain

    def test_legitimate_hyphen_preserved_in_finalize(self):
        raw = [RawSection(heading=None, page=1, text="data-driven privacy policy")]
        _, plain = finalize_sections(raw)
        assert "data-driven" in plain

    def test_offset_invariant_after_ligature_normalization(self):
        """Offsets must reference the normalized plain_text, not the raw text."""
        raw = [
            RawSection(heading="Policy", page=1, text="\ufb01rst clause of the policy."),
            RawSection(heading=None, page=1, text="Second clause is here."),
        ]
        sections, plain_text = finalize_sections(raw)
        for sec in sections:
            expected = (
                f"{sec.heading}\n\n{sec.text}" if sec.heading else sec.text
            )
            assert plain_text[sec.start_offset : sec.end_offset] == expected

    def test_offset_invariant_after_hyphen_break_normalization(self):
        raw = [
            RawSection(heading="Intro", page=1, text="infor-\nmation policy details here."),
        ]
        sections, plain_text = finalize_sections(raw)
        sec = sections[0]
        expected = f"{sec.heading}\n\n{sec.text}"
        assert plain_text[sec.start_offset : sec.end_offset] == expected
        # Confirm hyphen-break was actually joined
        assert "information" in sec.text
