"""Unit tests for Stage 2 provider-independent policy analysis service."""

from __future__ import annotations

from typing import Any

import pytest

from app.schemas.analysis import DisclosureStatus, FindingCategory
from app.schemas.document import ExtractionResult, ExtractionWarning
from app.services.ai.base import LLMProvider
from app.services.analysis.analyzer import (
    DocumentTooLargeError,
    EmptyDocumentError,
    InvalidModelResponseError,
    PolicyAnalysisService,
    ProviderFailureError,
    analyze_policy,
)
from app.services.extraction.utils import RawSection, finalize_sections


class MockLLMProvider(LLMProvider):
    """Deterministic mock LLMProvider for offline unit tests."""

    def __init__(
        self,
        response: Any = None,
        *,
        error: Exception | None = None,
    ) -> None:
        self._response = response
        self._error = error
        self.calls: list[dict[str, Any]] = []

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any],
    ) -> dict[str, Any]:
        self.calls.append(
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "response_schema": response_schema,
            }
        )
        if self._error is not None:
            raise self._error
        return self._response

    async def generate_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
    ) -> str:
        raise NotImplementedError("Not used in structured policy analysis.")


def _sample_extraction(
    *,
    title: str | None = "Acme Privacy Policy",
    warnings: list[ExtractionWarning] | None = None,
    quality_ok: bool = True,
) -> ExtractionResult:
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
            heading="Data Sharing and Retention",
            page=2,
            text=(
                "We may share data with service providers to operate our platform. "
                "We retain your account records as long as necessary."
            ),
        ),
    ]
    sections, plain_text = finalize_sections(raw)
    return ExtractionResult(
        title=title,
        source_type="pdf",
        total_chars=len(plain_text),
        total_pages=2,
        sections=sections,
        plain_text=plain_text,
        warnings=warnings or [],
        quality_ok=quality_ok,
    )


class TestPolicyAnalysisSuccess:
    async def test_successful_structured_analysis_with_offsets_and_metadata(self):
        extraction = _sample_extraction()
        provider = MockLLMProvider(
            {
                "summary": "Collects email/device IDs, shares with service providers, vague retention.",
                "findings": [
                    {
                        "category": "data_collection",
                        "title": "Account and device data collected",
                        "summary": "Collects email address and device identifiers at registration.",
                        "disclosure_status": "disclosed",
                        "evidence": [
                            {
                                "quote": "We collect your email address and device identifiers when you register."
                            }
                        ],
                    },
                    {
                        "category": "data_retention",
                        "title": "Indefinite retention wording",
                        "summary": "Retention duration is described vaguely without a concrete timeframe.",
                        "disclosure_status": "vague_or_ambiguous",
                        "evidence": [
                            {
                                "quote": "We retain your account records as long as necessary."
                            }
                        ],
                        "uncertainty_note": "No specific retention period in days or years.",
                    },
                ],
                "missing_disclosures": [
                    {
                        "category": "childrens_privacy",
                        "topic": "Children's age limit",
                        "description": "No minimum age or parental consent policy is stated.",
                        "status": "not_mentioned",
                    }
                ],
                "warnings": [],
            }
        )

        result = await analyze_policy(extraction, provider)

        assert len(provider.calls) == 1
        assert "offsets" not in str(provider.calls[0]["response_schema"]).lower() or (
            "start_offset" not in str(provider.calls[0]["response_schema"])
        )
        assert result.document_title == "Acme Privacy Policy"
        assert len(result.findings) == 2

        f1 = result.findings[0]
        assert f1.finding_id == "find-0001"
        assert f1.category == FindingCategory.DATA_COLLECTION
        assert f1.disclosure_status == DisclosureStatus.DISCLOSED
        ev1 = f1.evidence[0]
        assert extraction.plain_text[ev1.start_offset : ev1.end_offset] == ev1.quote
        assert ev1.section_id == "sec-0001"
        assert ev1.heading == "Data Collection"
        assert ev1.page == 1

        f2 = result.findings[1]
        assert f2.finding_id == "find-0002"
        assert f2.disclosure_status == DisclosureStatus.VAGUE_OR_AMBIGUOUS
        ev2 = f2.evidence[0]
        assert extraction.plain_text[ev2.start_offset : ev2.end_offset] == ev2.quote
        assert ev2.section_id == "sec-0002"
        assert ev2.page == 2

        assert len(result.missing_disclosures) == 1
        assert result.missing_disclosures[0].category == FindingCategory.CHILDRENS_PRIVACY

    async def test_llm_schema_excludes_internal_evidence_metadata(self):
        extraction = _sample_extraction()
        provider = MockLLMProvider(
            {
                "summary": "Collects email address.",
                "findings": [
                    {
                        "category": "data_collection",
                        "title": "Email collected",
                        "summary": "Collects email address.",
                        "disclosure_status": "disclosed",
                        "evidence": [{"quote": "We collect your email address"}],
                    }
                ],
                "missing_disclosures": [],
                "warnings": [],
            }
        )

        await analyze_policy(extraction, provider)

        assert len(provider.calls) == 1
        schema = provider.calls[0]["response_schema"]
        evidence_props = schema["$defs"]["_ProposedEvidence"]["properties"]
        assert list(evidence_props.keys()) == ["quote"]
        assert "preferred_section_id" not in evidence_props
        assert "occurrence_index" not in evidence_props

        sys_prompt = provider.calls[0]["system_prompt"]
        assert "section IDs" in sys_prompt
        assert "occurrence indices" in sys_prompt

    async def test_multi_section_numbered_policy_associates_sections_and_pages(self):
        raw = [
            RawSection(
                heading="1. Data Collection",
                page=1,
                text="We collect your name, email address, and billing details when you create an account.",
            ),
            RawSection(
                heading="2. Cookies and Advertising",
                page=1,
                text="We use analytics cookies and advertising pixels to measure campaign performance.",
            ),
            RawSection(
                heading="3. Third-Party Sharing",
                page=2,
                text="We share payment details only with PCI-compliant payment processors.",
            ),
            RawSection(
                heading="4. Data Retention",
                page=2,
                text="We retain transaction records for seven years to comply with tax obligations.",
            ),
            RawSection(
                heading="5. Security Measures",
                page=3,
                text="All data in transit is protected using TLS encryption and strict access controls.",
            ),
        ]
        sections, plain_text = finalize_sections(raw)
        extraction = ExtractionResult(
            title="ClearCart Privacy Policy",
            source_type="pdf",
            total_chars=len(plain_text),
            total_pages=3,
            sections=sections,
            plain_text=plain_text,
            warnings=[],
            quality_ok=True,
        )
        provider = MockLLMProvider(
            {
                "summary": "Covers collection, cookies, payment sharing, 7-year retention, and TLS security.",
                "findings": [
                    {
                        "category": "data_collection",
                        "title": "Account and billing data collected",
                        "summary": "Collects name, email, and billing details on signup.",
                        "disclosure_status": "disclosed",
                        "evidence": [
                            {"quote": "We collect your name, email address, and billing details when you create an account."}
                        ],
                    },
                    {
                        "category": "cookies_tracking",
                        "title": "Analytics cookies and ad pixels",
                        "summary": "Uses cookies and pixels for campaign measurement.",
                        "disclosure_status": "disclosed",
                        "evidence": [
                            {"quote": "We use analytics cookies and advertising pixels to measure campaign performance."}
                        ],
                    },
                    {
                        "category": "data_sharing",
                        "title": "Payment processor sharing",
                        "summary": "Shares payment details with PCI-compliant processors.",
                        "disclosure_status": "disclosed",
                        "evidence": [
                            {"quote": "We share payment details only with PCI-compliant payment processors."}
                        ],
                    },
                    {
                        "category": "data_retention",
                        "title": "Seven-year transaction retention",
                        "summary": "Retains transaction records for seven years.",
                        "disclosure_status": "disclosed",
                        "evidence": [
                            {"quote": "We retain transaction records for seven years to comply with tax obligations."}
                        ],
                    },
                    {
                        "category": "security",
                        "title": "TLS encryption and access controls",
                        "summary": "Protects data in transit with TLS.",
                        "disclosure_status": "disclosed",
                        "evidence": [
                            {"quote": "All data in transit is protected using TLS encryption and strict access controls."}
                        ],
                    },
                ],
                "missing_disclosures": [],
                "warnings": [],
            }
        )

        result = await analyze_policy(extraction, provider)

        assert len(result.findings) == 5
        expected_meta = [
            ("sec-0001", "1. Data Collection", 1),
            ("sec-0002", "2. Cookies and Advertising", 1),
            ("sec-0003", "3. Third-Party Sharing", 2),
            ("sec-0004", "4. Data Retention", 2),
            ("sec-0005", "5. Security Measures", 3),
        ]
        for finding, (exp_id, exp_heading, exp_page) in zip(result.findings, expected_meta, strict=True):
            ev = finding.evidence[0]
            assert ev.section_id == exp_id
            assert ev.heading == exp_heading
            assert ev.page == exp_page
            assert plain_text[ev.start_offset : ev.end_offset] == ev.quote

    async def test_multiple_evidence_references_and_repeated_quotations(self):
        extraction = _sample_extraction()
        repeated = "We may share data with service providers"
        retention_quote = "We retain your account records as long as necessary."
        provider = MockLLMProvider(
            {
                "summary": "Service provider sharing and retention disclosures.",
                "findings": [
                    {
                        "category": "data_sharing",
                        "title": "Sharing with service providers",
                        "summary": "States sharing with service providers.",
                        "disclosure_status": "disclosed",
                        "evidence": [
                            {"quote": repeated},
                            {"quote": repeated},
                        ],
                    },
                    {
                        "category": "data_retention",
                        "title": "Vague retention term",
                        "summary": "Retention uses open-ended phrasing.",
                        "disclosure_status": "vague_or_ambiguous",
                        "evidence": [
                            {"quote": retention_quote},
                        ],
                    },
                ],
                "missing_disclosures": [],
                "warnings": [],
            }
        )

        result = await analyze_policy(extraction, provider)

        assert len(result.findings) == 2
        refs = result.findings[0].evidence
        assert len(refs) == 2
        for ref in refs:
            assert ref.section_id == "sec-0001"
            assert ref.heading == "Data Collection"
            assert ref.page == 1
            assert ref.occurrence_index == 0
            assert extraction.plain_text[ref.start_offset : ref.end_offset] == repeated

        ret_ref = result.findings[1].evidence[0]
        assert ret_ref.section_id == "sec-0002"
        assert ret_ref.page == 2
        assert extraction.plain_text[ret_ref.start_offset : ret_ref.end_offset] == retention_quote


class TestEvidenceRejection:
    async def test_fabricated_quotation_drops_unsupported_finding_with_warning(self):
        extraction = _sample_extraction()
        provider = MockLLMProvider(
            {
                "summary": "Contains one valid and one fabricated finding.",
                "findings": [
                    {
                        "category": "security",
                        "title": "Fabricated encryption claim",
                        "summary": "Claims AES-256 encryption.",
                        "disclosure_status": "disclosed",
                        "evidence": [
                            {"quote": "All user records are encrypted with AES-256."}
                        ],
                    },
                    {
                        "category": "data_collection",
                        "title": "Email collection",
                        "summary": "Collects email address.",
                        "disclosure_status": "disclosed",
                        "evidence": [
                            {
                                "quote": "We collect your email address",
                            },
                            {
                                "quote": "This second quote is fabricated.",
                            },
                        ],
                    },
                ],
                "missing_disclosures": [],
                "warnings": [],
            }
        )

        result = await analyze_policy(extraction, provider)

        # Fabricated-only finding is rejected; mixed finding keeps only verified evidence.
        assert len(result.findings) == 1
        assert result.findings[0].finding_id == "find-0001"
        assert result.findings[0].title == "Email collection"
        assert len(result.findings[0].evidence) == 1
        assert result.findings[0].evidence[0].quote == "We collect your email address"

        joined_warnings = "\n".join(result.warnings)
        assert "Fabricated encryption claim" in joined_warnings
        assert "no verifiable evidence" in joined_warnings
        assert "This second quote is fabricated" not in joined_warnings or "Rejected unverifiable quotation" in joined_warnings

    async def test_all_findings_rejected_replaces_uncorroborated_summary_and_warns(self):
        extraction = _sample_extraction()
        uncorroborated_summary = "Claims strict zero-retention and military-grade encryption."
        provider = MockLLMProvider(
            {
                "summary": uncorroborated_summary,
                "findings": [
                    {
                        "category": "security",
                        "title": "Fabricated encryption claim",
                        "summary": "Claims military-grade encryption.",
                        "disclosure_status": "disclosed",
                        "evidence": [
                            {"quote": "All data uses military-grade encryption."}
                        ],
                    },
                    {
                        "category": "data_retention",
                        "title": "Paraphrased retention claim",
                        "summary": "Paraphrases retention inaccurately.",
                        "disclosure_status": "disclosed",
                        "evidence": [
                            {"quote": "We delete all accounts within 24 hours."}
                        ],
                    },
                ],
                "missing_disclosures": [
                    {
                        "category": "childrens_privacy",
                        "topic": "Children's privacy",
                        "description": "Not mentioned in policy.",
                        "status": "not_mentioned",
                    }
                ],
                "warnings": [],
            }
        )

        result = await analyze_policy(extraction, provider)

        assert result.findings == []
        assert result.summary != uncorroborated_summary
        assert "failed evidence verification" in result.summary.lower()
        assert len(result.missing_disclosures) == 1
        joined_warnings = "\n".join(result.warnings)
        assert "All proposed findings failed evidence verification" in joined_warnings
        assert "Fabricated encryption claim" in joined_warnings
        assert "Paraphrased retention claim" in joined_warnings

    async def test_stray_extra_section_id_in_model_payload_does_not_reject_valid_quote(self):
        extraction = _sample_extraction()
        provider = MockLLMProvider(
            {
                "summary": "Collects email address.",
                "findings": [
                    {
                        "category": "data_collection",
                        "title": "Email collected",
                        "summary": "Collects email address.",
                        "disclosure_status": "disclosed",
                        "evidence": [
                            {
                                "quote": "We collect your email address and device identifiers when you register.",
                                "preferred_section_id": "1. Wrong Section Label",
                                "occurrence_index": 99,
                            }
                        ],
                    }
                ],
                "missing_disclosures": [],
                "warnings": [],
            }
        )

        result = await analyze_policy(extraction, provider)

        assert len(result.findings) == 1
        ev = result.findings[0].evidence[0]
        assert ev.section_id == "sec-0001"
        assert ev.occurrence_index == 0
        assert extraction.plain_text[ev.start_offset : ev.end_offset] == ev.quote


class TestErrorAndQualityHandling:
    async def test_empty_or_whitespace_document_raises_empty_document_error(self):
        provider = MockLLMProvider({})
        empty = ExtractionResult(
            source_type="txt",
            total_chars=0,
            total_pages=None,
            sections=[],
            plain_text="   \n\t ",
            warnings=[],
            quality_ok=False,
        )

        with pytest.raises(EmptyDocumentError):
            await analyze_policy(empty, provider)
        assert provider.calls == []

    async def test_oversized_document_raises_instead_of_truncating(self):
        extraction = _sample_extraction()
        provider = MockLLMProvider({})
        service = PolicyAnalysisService(provider, max_input_chars=20)

        with pytest.raises(DocumentTooLargeError, match="exceeds"):
            await service.analyze(extraction)
        assert provider.calls == []

    async def test_provider_failure_wrapped_in_provider_failure_error(self):
        extraction = _sample_extraction()
        provider = MockLLMProvider(error=RuntimeError("Upstream timeout"))

        with pytest.raises(ProviderFailureError, match="Upstream timeout"):
            await analyze_policy(extraction, provider)

    async def test_invalid_model_output_raises_invalid_model_response_error(self):
        extraction = _sample_extraction()

        bad_type_provider = MockLLMProvider(["not", "a", "dict"])
        with pytest.raises(InvalidModelResponseError, match="non-object"):
            await analyze_policy(extraction, bad_type_provider)

        bad_schema_provider = MockLLMProvider(
            {
                "summary": "Valid summary",
                "findings": [
                    {
                        "category": "not_a_real_category",
                        "title": "Bad",
                        "summary": "Bad",
                        "disclosure_status": "disclosed",
                        "evidence": [],
                    }
                ],
            }
        )
        with pytest.raises(InvalidModelResponseError, match="schema validation"):
            await analyze_policy(extraction, bad_schema_provider)

    async def test_poor_quality_extraction_warnings_propagated(self):
        extraction = _sample_extraction(
            warnings=[
                ExtractionWarning(
                    code="PARTIAL_SCANNED_PAGES",
                    message="Page 3 could not be extracted.",
                    severity="warning",
                )
            ],
            quality_ok=False,
        )
        provider = MockLLMProvider(
            {
                "summary": "Partial policy text analysed.",
                "findings": [
                    {
                        "category": "data_collection",
                        "title": "Email collected",
                        "summary": "Collects email address.",
                        "disclosure_status": "disclosed",
                        "evidence": [{"quote": "We collect your email address"}],
                    }
                ],
                "missing_disclosures": [],
                "warnings": [],
            }
        )

        result = await analyze_policy(extraction, provider)

        joined = "\n".join(result.warnings)
        assert "quality errors" in joined
        assert "PARTIAL_SCANNED_PAGES" in joined
