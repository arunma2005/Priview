"""M1 & M1.1 backend tests: document upload, paste extraction, offsets, and edge cases."""

from __future__ import annotations

import io

import pymupdf
from docx import Document
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app

client = TestClient(app)


def _make_txt(content: str) -> bytes:
    return content.encode("utf-8")


def _make_pdf_text(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 100), text, fontsize=11)
    return doc.tobytes()


def _make_password_pdf(text: str, user_pw: str = "secret") -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 100), text, fontsize=11)
    return doc.tobytes(
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        user_pw=user_pw,
        owner_pw="owner-secret",
    )


def _make_scanned_pdf(pages: int = 1) -> bytes:
    """Create a PDF with vector graphics only (no selectable text)."""
    doc = pymupdf.open()
    for _ in range(pages):
        page = doc.new_page()
        page.draw_rect(pymupdf.Rect(50, 50, 200, 200), color=(0, 0, 0))
    return doc.tobytes()


def _make_partial_scanned_pdf(text: str) -> bytes:
    """Page 1 has selectable text; page 2 has no selectable text."""
    doc = pymupdf.open()
    page1 = doc.new_page()
    page1.insert_text((50, 100), text, fontsize=11)
    page2 = doc.new_page()
    page2.draw_rect(pymupdf.Rect(50, 50, 200, 200), color=(0, 0, 0))
    return doc.tobytes()


def _make_docx(text: str) -> bytes:
    doc = Document()
    doc.add_paragraph(text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _make_docx_with_headings_and_table() -> bytes:
    doc = Document()
    doc.add_heading("Data Collection", level=1)
    doc.add_paragraph("We collect account details when you register.")
    doc.add_heading("Retention Schedule", level=2)
    table = doc.add_table(rows=3, cols=2)
    table.cell(0, 0).text = "Category"
    table.cell(0, 1).text = "Retention"
    table.cell(1, 0).text = "Access logs"
    table.cell(1, 1).text = "30 days"
    # Merged row across both columns to verify deduplication
    merged = table.cell(2, 0).merge(table.cell(2, 1))
    merged.text = "Backups are purged after 90 days."
    doc.add_paragraph("Contact privacy@example.com for deletions.")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _assert_valid_offsets(extraction: dict) -> None:
    """Independently verify that every section's offsets match plain_text exactly."""
    plain = extraction["plain_text"]
    prev_end = 0
    seen_ids: set[str] = set()
    for section in extraction["sections"]:
        sid = section["section_id"]
        assert sid and sid not in seen_ids
        seen_ids.add(sid)

        start = section["start_offset"]
        end = section["end_offset"]
        assert 0 <= start < end <= len(plain)
        assert start >= prev_end
        prev_end = end

        expected_slice = (
            f"{section['heading']}\n\n{section['text']}"
            if section["heading"]
            else section["text"]
        )
        assert plain[start:end] == expected_slice


class TestPasteEndpoint:
    def test_paste_valid_text_returns_200(self):
        resp = client.post(
            "/api/v1/documents/paste",
            json={
                "text": "Privacy Policy\n\nWe collect your name and email address to operate our service.",
                "title": "  Acme Privacy Policy  ",
            },
        )
        assert resp.status_code == 200
        data = resp.json()["extraction"]
        assert data["title"] == "Acme Privacy Policy"
        assert data["source_type"] == "paste"
        assert data["total_chars"] > 0
        assert isinstance(data["sections"], list)
        assert data["plain_text"]
        _assert_valid_offsets(data)

    def test_paste_empty_string_returns_422(self):
        resp = client.post("/api/v1/documents/paste", json={"text": ""})
        assert resp.status_code == 422

    def test_paste_whitespace_only_returns_422(self):
        resp = client.post("/api/v1/documents/paste", json={"text": "   \n\t  "})
        assert resp.status_code == 422

    def test_paste_very_short_text_has_warning(self):
        resp = client.post("/api/v1/documents/paste", json={"text": "Hi"})
        assert resp.status_code == 200
        warnings = resp.json()["extraction"]["warnings"]
        codes = [w["code"] for w in warnings]
        assert "VERY_SHORT_EXTRACTION" in codes

    def test_paste_preserves_markdown_headings_and_stable_offsets(self):
        md = "# PRIVACY POLICY\n\nWe use your data.\n\n## Data Sharing\n\nWe share with partners."
        resp1 = client.post("/api/v1/documents/paste", json={"text": md})
        resp2 = client.post("/api/v1/documents/paste", json={"text": md})
        assert resp1.status_code == 200
        data1 = resp1.json()["extraction"]
        data2 = resp2.json()["extraction"]
        headings = [s["heading"] for s in data1["sections"] if s.get("heading")]
        assert any("PRIVACY POLICY" in h for h in headings)
        assert any("Data Sharing" in h for h in headings)
        _assert_valid_offsets(data1)
        assert [s["section_id"] for s in data1["sections"]] == [
            s["section_id"] for s in data2["sections"]
        ]


class TestUploadTxtAndLimits:
    def test_txt_upload_returns_200_with_title_and_offsets(self):
        content = "# Overview\n\nWe collect name, email and device info to deliver our service."
        resp = client.post(
            "/api/v1/documents/upload",
            data={"title": "Service Terms"},
            files={"file": ("policy.txt", _make_txt(content), "text/plain")},
        )
        assert resp.status_code == 200
        data = resp.json()["extraction"]
        assert data["title"] == "Service Terms"
        assert data["source_type"] == "txt"
        assert data["quality_ok"] is True
        _assert_valid_offsets(data)

    def test_empty_file_returns_422(self):
        resp = client.post(
            "/api/v1/documents/upload",
            files={"file": ("policy.txt", b"", "text/plain")},
        )
        assert resp.status_code == 422

    def test_unsupported_extension_rejected(self):
        resp = client.post(
            "/api/v1/documents/upload",
            files={"file": ("policy.csv", b"a,b,c", "text/csv")},
        )
        assert resp.status_code == 422

    def test_oversized_file_rejected(self):
        big = b"x" * (11 * 1024 * 1024)
        resp = client.post(
            "/api/v1/documents/upload",
            files={"file": ("big.txt", big, "text/plain")},
        )
        assert resp.status_code == 413

    def test_configurable_max_upload_bytes_enforced(self, monkeypatch):
        # 100 KB limit across multiple 64 KB chunks
        monkeypatch.setenv("MAX_UPLOAD_BYTES", "102400")
        get_settings.cache_clear()
        try:
            oversized = b"a" * 160_000
            resp_over = client.post(
                "/api/v1/documents/upload",
                files={"file": ("over.txt", oversized, "text/plain")},
            )
            assert resp_over.status_code == 413
            assert "102,400 bytes" in resp_over.json()["detail"]

            within = b"Privacy policy text within limit."
            resp_ok = client.post(
                "/api/v1/documents/upload",
                files={"file": ("ok.txt", within, "text/plain")},
            )
            assert resp_ok.status_code == 200
        finally:
            get_settings.cache_clear()


class TestUploadPdf:
    def test_valid_pdf_returns_200_and_verifiable_offsets(self):
        pdf_bytes = _make_pdf_text(
            "Privacy Policy\n\nWe collect name and email.\n\nData Sharing\n\nShared with partners."
        )
        resp = client.post(
            "/api/v1/documents/upload",
            files={"file": ("policy.pdf", pdf_bytes, "application/pdf")},
        )
        assert resp.status_code == 200
        data = resp.json()["extraction"]
        assert data["source_type"] == "pdf"
        assert data["total_pages"] == 1
        assert data["total_chars"] > 0
        _assert_valid_offsets(data)

    def test_corrupted_pdf_returns_error_warning(self):
        resp = client.post(
            "/api/v1/documents/upload",
            files={"file": ("bad.pdf", b"not a pdf at all", "application/pdf")},
        )
        assert resp.status_code == 200
        data = resp.json()["extraction"]
        codes = [w["code"] for w in data["warnings"]]
        assert "PDF_OPEN_ERROR" in codes
        assert data["quality_ok"] is False

    def test_password_protected_pdf_returns_password_error(self):
        locked_pdf = _make_password_pdf("Secret privacy terms inside.")
        resp = client.post(
            "/api/v1/documents/upload",
            files={"file": ("locked.pdf", locked_pdf, "application/pdf")},
        )
        assert resp.status_code == 200
        data = resp.json()["extraction"]
        codes = [w["code"] for w in data["warnings"]]
        assert "PASSWORD_PROTECTED_PDF" in codes
        assert "SCANNED_PDF_NO_OCR" not in codes
        assert data["quality_ok"] is False
        assert data["plain_text"] == ""

    def test_scanned_pdf_returns_scanned_error(self):
        scanned = _make_scanned_pdf(pages=2)
        resp = client.post(
            "/api/v1/documents/upload",
            files={"file": ("scanned.pdf", scanned, "application/pdf")},
        )
        assert resp.status_code == 200
        data = resp.json()["extraction"]
        codes = [w["code"] for w in data["warnings"]]
        assert "SCANNED_PDF_NO_OCR" in codes
        assert data["quality_ok"] is False
        assert data["total_pages"] == 2

    def test_partial_scanned_pdf_warns_and_preserves_text_pages(self):
        partial = _make_partial_scanned_pdf(
            "We collect your email address and usage logs to run the service."
        )
        resp = client.post(
            "/api/v1/documents/upload",
            files={"file": ("partial.pdf", partial, "application/pdf")},
        )
        assert resp.status_code == 200
        data = resp.json()["extraction"]
        codes = [w["code"] for w in data["warnings"]]
        assert "PARTIAL_SCANNED_PAGES" in codes
        assert data["total_pages"] == 2
        assert all(s["page"] == 1 for s in data["sections"])
        _assert_valid_offsets(data)


class TestUploadDocx:
    def test_valid_docx_returns_200(self):
        content = "We collect your name, email address and device identifiers to deliver our service reliably."
        docx_bytes = _make_docx(content)
        mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        resp = client.post(
            "/api/v1/documents/upload",
            files={"file": ("policy.docx", docx_bytes, mime)},
        )
        assert resp.status_code == 200
        data = resp.json()["extraction"]
        assert data["source_type"] == "docx"
        assert data["quality_ok"] is True
        _assert_valid_offsets(data)

    def test_docx_extracts_headings_and_tables_in_order(self):
        docx_bytes = _make_docx_with_headings_and_table()
        mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        resp = client.post(
            "/api/v1/documents/upload",
            files={"file": ("tables.docx", docx_bytes, mime)},
        )
        assert resp.status_code == 200
        data = resp.json()["extraction"]
        sections = data["sections"]
        assert len(sections) == 2
        assert sections[0]["heading"] == "Data Collection"
        assert "account details" in sections[0]["text"]
        assert sections[1]["heading"] == "Retention Schedule"
        assert "Category | Retention" in sections[1]["text"]
        assert "Access logs | 30 days" in sections[1]["text"]
        # Merged cell should not be duplicated as "Backups... | Backups..."
        assert sections[1]["text"].count("Backups are purged after 90 days.") == 1
        assert "Contact privacy@example.com" in sections[1]["text"]
        _assert_valid_offsets(data)

    def test_corrupted_docx_returns_error_warning(self):
        mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        resp = client.post(
            "/api/v1/documents/upload",
            files={"file": ("bad.docx", b"PK corrupted", mime)},
        )
        assert resp.status_code == 200
        data = resp.json()["extraction"]
        codes = [w["code"] for w in data["warnings"]]
        assert "DOCX_OPEN_ERROR" in codes
        assert data["quality_ok"] is False
