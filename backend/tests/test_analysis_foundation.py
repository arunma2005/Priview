"""Unit tests for Stage 1 analysis schemas and programmatic evidence validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas.analysis import (
    AnalysisResult,
    DisclosureStatus,
    EvidenceReference,
    FindingCategory,
    MissingInformationDisclosure,
    PolicyFinding,
)
from app.services.analysis.evidence import (
    EvidenceValidationError,
    find_all_evidence,
    try_verify_quotation,
    verify_quotation,
)
from app.services.extraction.utils import RawSection, finalize_sections


def _sample_document():
    """Build a multi-section, multi-page document using finalize_sections."""
    raw = [
        RawSection(
            heading="Data Collection",
            page=1,
            text=(
                "We collect your email address and device identifiers when you register. "
                "We may share data with service providers."
            ),
        ),
        RawSection(
            heading="Data Sharing",
            page=2,
            text=(
                "We may share data with service providers to operate our platform. "
                "We do not sell your personal information."
            ),
        ),
        RawSection(
            heading="Retention",
            page=3,
            text="We retain your account records as long as necessary for business purposes.",
        ),
    ]
    return finalize_sections(raw)


class TestAnalysisSchemas:
    def test_evidence_reference_rejects_invalid_offset_order(self):
        with pytest.raises(ValidationError):
            EvidenceReference(quote="email", start_offset=10, end_offset=10)

        with pytest.raises(ValidationError):
            EvidenceReference(quote="email", start_offset=15, end_offset=10)

    def test_analysis_result_roundtrip_with_findings_and_missing_disclosures(self):
        sections, plain_text = _sample_document()
        ref = verify_quotation(
            plain_text,
            "We collect your email address and device identifiers when you register.",
            sections=sections,
        )
        finding = PolicyFinding(
            finding_id="find-0001",
            category=FindingCategory.DATA_COLLECTION,
            title="Account and device data collected",
            summary="Collects email address and device identifiers upon registration.",
            disclosure_status=DisclosureStatus.DISCLOSED,
            evidence=[ref],
        )
        missing = MissingInformationDisclosure(
            category=FindingCategory.CHILDRENS_PRIVACY,
            topic="Children's data age threshold",
            description="The policy does not state a minimum age or parental consent process.",
            status=DisclosureStatus.NOT_MENTIONED,
        )
        result = AnalysisResult(
            document_title="Acme Privacy Policy",
            summary="Covers collection, sharing, and retention with some vague retention terms.",
            findings=[finding],
            missing_disclosures=[missing],
            warnings=["Retention period is not specified in concrete days or months."],
        )

        dumped = result.model_dump()
        restored = AnalysisResult.model_validate(dumped)
        assert restored.document_title == "Acme Privacy Policy"
        assert restored.findings[0].category == FindingCategory.DATA_COLLECTION
        assert restored.findings[0].evidence[0].section_id == "sec-0001"
        assert restored.missing_disclosures[0].status == DisclosureStatus.NOT_MENTIONED


class TestEvidenceValidation:
    def test_valid_quotation_computes_exact_offsets_and_section_metadata(self):
        sections, plain_text = _sample_document()
        quote = "We do not sell your personal information."

        ref = verify_quotation(plain_text, quote, sections=sections)

        assert ref.quote == quote
        assert plain_text[ref.start_offset : ref.end_offset] == quote
        assert ref.section_id == "sec-0002"
        assert ref.heading == "Data Sharing"
        assert ref.page == 2
        assert ref.occurrence_index == 0

    def test_valid_quotation_without_sections_leaves_structure_fields_none(self):
        plain_text = "We collect your email address when you sign up."
        quote = "your email address"

        ref = verify_quotation(plain_text, quote)

        assert plain_text[ref.start_offset : ref.end_offset] == quote
        assert ref.section_id is None
        assert ref.heading is None
        assert ref.page is None
        assert ref.occurrence_index == 0

    def test_invalid_or_paraphrased_quotation_is_rejected(self):
        sections, plain_text = _sample_document()

        with pytest.raises(EvidenceValidationError, match="not found"):
            verify_quotation(
                plain_text,
                "We never share your email with any third party.",
                sections=sections,
            )

        res = try_verify_quotation(
            plain_text,
            "We sell your personal information.",
            sections=sections,
        )
        assert res.verified is False
        assert res.evidence is None
        assert res.match_count == 0
        assert res.reason is not None

    def test_empty_or_whitespace_quotation_or_source_is_rejected(self):
        with pytest.raises(EvidenceValidationError):
            verify_quotation("Some policy text.", "")

        with pytest.raises(EvidenceValidationError):
            verify_quotation("Some policy text.", "   \n\t ")

        with pytest.raises(EvidenceValidationError):
            verify_quotation("", "Some policy text.")

    def test_repeated_quotation_handles_occurrence_index_and_all_matches(self):
        sections, plain_text = _sample_document()
        repeated_quote = "We may share data with service providers"

        all_refs = find_all_evidence(plain_text, repeated_quote, sections=sections)
        assert len(all_refs) == 2
        assert all_refs[0].section_id == "sec-0001"
        assert all_refs[0].page == 1
        assert all_refs[0].occurrence_index == 0
        assert all_refs[1].section_id == "sec-0002"
        assert all_refs[1].page == 2
        assert all_refs[1].occurrence_index == 1
        for ref in all_refs:
            assert plain_text[ref.start_offset : ref.end_offset] == repeated_quote

        # Default selects first occurrence
        first = verify_quotation(plain_text, repeated_quote, sections=sections)
        assert first == all_refs[0]

        # Explicit occurrence_index=1 selects second occurrence
        second = verify_quotation(
            plain_text,
            repeated_quote,
            sections=sections,
            occurrence_index=1,
        )
        assert second == all_refs[1]

        # Out-of-range occurrence_index is rejected
        with pytest.raises(EvidenceValidationError, match="out of range"):
            verify_quotation(
                plain_text,
                repeated_quote,
                sections=sections,
                occurrence_index=2,
            )

    def test_repeated_quotation_disambiguated_by_preferred_section_id(self):
        sections, plain_text = _sample_document()
        repeated_quote = "We may share data with service providers"

        ref = verify_quotation(
            plain_text,
            repeated_quote,
            sections=sections,
            preferred_section_id="sec-0002",
        )
        assert ref.section_id == "sec-0002"
        assert ref.heading == "Data Sharing"
        assert ref.page == 2
        assert ref.occurrence_index == 1
        assert plain_text[ref.start_offset : ref.end_offset] == repeated_quote

        with pytest.raises(EvidenceValidationError, match="sec-0003"):
            verify_quotation(
                plain_text,
                repeated_quote,
                sections=sections,
                preferred_section_id="sec-0003",
            )
