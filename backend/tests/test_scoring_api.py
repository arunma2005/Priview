"""Tests for M3.3 POST /api/v1/analysis/score, evidence revalidation, and M2 compatibility."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.schemas.analysis import (
    AnalysisResult,
    DataCategory,
    DisclosureStatus,
    EvidenceReference,
    FindingCategory,
    PolicyFinding,
    PracticeContext,
    PracticePurpose,
    PracticeStance,
    RecipientType,
)
from app.schemas.preferences import (
    PreferenceDimension,
    PreferenceEntry,
    PreferenceLevel,
    PreferenceProfile,
    PreferenceSource,
)
from app.services.extraction.dispatcher import extract_from_paste

client = TestClient(app)


def _sample_extraction_and_analysis():
    text = (
        "# 1. Data Sharing\n\n"
        "We share your payment details with our payment processor to complete orders.\n\n"
        "# 2. Cookies\n\n"
        "We share browsing activity with advertising partners for targeted ads.\n\n"
        "# 3. Children's Privacy\n\n"
        "Our service is not intended for children under 13."
    )
    ext = extract_from_paste(text, title="ClearCart Policy")
    q1 = "We share your payment details with our payment processor to complete orders."
    q2 = "We share browsing activity with advertising partners for targeted ads."
    q3 = "Our service is not intended for children under 13."

    def _ref(quote: str, sec_idx: int) -> EvidenceReference:
        idx = ext.plain_text.index(quote)
        sec = ext.sections[sec_idx]
        return EvidenceReference(
            quote=quote,
            start_offset=idx,
            end_offset=idx + len(quote),
            section_id=sec.section_id,
            heading=sec.heading,
            page=sec.page,
            occurrence_index=0,
        )

    analysis = AnalysisResult(
        document_title="ClearCart Policy",
        summary="Shares payment details with processors and browsing data for ads.",
        findings=[
            PolicyFinding(
                finding_id="find-0001",
                category=FindingCategory.DATA_SHARING,
                title="Payment processing",
                summary="Shares payment details with payment processors.",
                disclosure_status=DisclosureStatus.DISCLOSED,
                practice_stance=PracticeStance.NECESSARY_OR_STANDARD,
                context=PracticeContext(
                    purpose=PracticePurpose.SERVICE_DELIVERY,
                    recipient=RecipientType.PAYMENT_PROCESSOR,
                    data_category=DataCategory.PAYMENT_BILLING,
                ),
                evidence=[_ref(q1, 0)],
            ),
            PolicyFinding(
                finding_id="find-0002",
                category=FindingCategory.COOKIES_TRACKING,
                title="Targeted advertising",
                summary="Shares browsing activity for targeted ads.",
                disclosure_status=DisclosureStatus.DISCLOSED,
                practice_stance=PracticeStance.INTRUSIVE_OR_BROAD,
                context=PracticeContext(
                    purpose=PracticePurpose.ADVERTISING,
                    recipient=RecipientType.ADVERTISING_PARTNER,
                    data_category=DataCategory.USAGE_BROWSING,
                ),
                evidence=[_ref(q2, 1)],
            ),
            PolicyFinding(
                finding_id="find-0003",
                category=FindingCategory.CHILDRENS_PRIVACY,
                title="Minimum age limit",
                summary="Not intended for children under 13.",
                disclosure_status=DisclosureStatus.DISCLOSED,
                practice_stance=PracticeStance.PROTECTIVE,
                evidence=[_ref(q3, 2)],
            ),
        ],
    )
    return ext, analysis


class TestScoringEndpoint:
    def test_valid_scoring_request_preserves_verified_metadata_and_governance_findings(
        self, monkeypatch
    ):
        # Ensure scoring never touches the LLM provider even when AI_PROVIDER=none.
        monkeypatch.setenv("AI_PROVIDER", "none")
        monkeypatch.setattr(
            "app.services.ai.factory.get_llm_provider",
            lambda *_: (_ for _ in ()).throw(AssertionError("LLM must not be called")),
        )
        get_settings.cache_clear()
        try:
            ext, analysis = _sample_extraction_and_analysis()
            profile = PreferenceProfile(
                entries=[
                    PreferenceEntry(
                        preference_id="p-share",
                        dimension=PreferenceDimension.THIRD_PARTY_SHARING,
                        level=PreferenceLevel.BALANCED,
                    ),
                    PreferenceEntry(
                        preference_id="p-ads",
                        dimension=PreferenceDimension.TARGETED_ADVERTISING,
                        level=PreferenceLevel.STRICT,
                    ),
                ]
            )

            resp = client.post(
                "/api/v1/analysis/score",
                json={
                    "analysis": analysis.model_dump(mode="json"),
                    "source_text": ext.plain_text,
                    "extraction_quality_ok": True,
                    "preference_profile": profile.model_dump(mode="json"),
                    "sections": [s.model_dump(mode="json") for s in ext.sections],
                },
            )
            assert resp.status_code == 200
            body = resp.json()

            assert body["revalidation_warnings"] == []
            assert body["safety_score"]["status"] == "computed"
            assert body["safety_score"]["score"] is not None
            # Governance finding (childrens_privacy) does not enter the 8-dim Safety Score
            assert "childrens_privacy" not in body["safety_score"]["evaluated_dimensions"]

            # Fit score computes across answered dimensions (aligned sharing, conflicting ads)
            assert body["fit_score"]["status"] == "computed"
            assert body["fit_score"]["score"] is not None

            # Evidence metadata preserved from verified sections
            ads_factor = next(
                f
                for f in body["fit_score"]["factors"]
                if f["dimension"] == "targeted_advertising"
            )
            assert ads_factor["evidence"][0]["section_id"] == "sec-0002"
            assert ads_factor["evidence"][0]["heading"] == "2. Cookies"

            # Governance finding preserved in coverage_report evaluations as unsupported_practice
            gov_eval = next(
                e
                for e in body["coverage_report"]["evaluations"]
                if e["practice_id"] == "find-0003"
            )
            assert gov_eval["coverage_status"] == "unsupported_practice"
        finally:
            get_settings.cache_clear()

    def test_missing_or_unanswered_profile_computes_safety_and_returns_unanswered_fit(self):
        ext, analysis = _sample_extraction_and_analysis()

        # 1. Missing preference_profile
        resp_missing = client.post(
            "/api/v1/analysis/score",
            json={
                "analysis": analysis.model_dump(mode="json"),
                "source_text": ext.plain_text,
                "extraction_quality_ok": True,
            },
        )
        assert resp_missing.status_code == 200
        body_missing = resp_missing.json()
        assert body_missing["safety_score"]["status"] == "computed"
        assert body_missing["safety_score"]["score"] is not None
        assert body_missing["fit_score"]["status"] == "unanswered"
        assert body_missing["fit_score"]["score"] is None
        assert len(body_missing["coverage_report"]["proposed_questions"]) >= 2

        # 2. Unanswered / unsure / suggested_inferred profile
        unanswered_profile = PreferenceProfile(
            entries=[
                PreferenceEntry(
                    preference_id="p1",
                    dimension=PreferenceDimension.THIRD_PARTY_SHARING,
                    level=None,
                ),
                PreferenceEntry(
                    preference_id="p2",
                    dimension=PreferenceDimension.TARGETED_ADVERTISING,
                    level=PreferenceLevel.UNSURE,
                ),
                PreferenceEntry(
                    preference_id="p3",
                    dimension=PreferenceDimension.DATA_RETENTION,
                    level=PreferenceLevel.RELAXED,
                    source=PreferenceSource.SUGGESTED_INFERRED,
                ),
            ]
        )
        resp_unanswered = client.post(
            "/api/v1/analysis/score",
            json={
                "analysis": analysis.model_dump(mode="json"),
                "source_text": ext.plain_text,
                "extraction_quality_ok": True,
                "preference_profile": unanswered_profile.model_dump(mode="json"),
            },
        )
        assert resp_unanswered.status_code == 200
        body_unanswered = resp_unanswered.json()
        assert body_unanswered["safety_score"]["status"] == "computed"
        assert body_unanswered["fit_score"]["status"] == "unanswered"
        assert body_unanswered["fit_score"]["score"] is None

    def test_rejects_fabricated_quotation_and_incorrect_offsets_during_revalidation(self):
        ext, analysis = _sample_extraction_and_analysis()

        # Tamper find-0001 with fabricated quote and find-0002 with wrong offsets.
        real_quote = analysis.findings[1].evidence[0].quote
        tampered = analysis.model_copy(
            update={
                "findings": [
                    analysis.findings[0].model_copy(
                        update={
                            "evidence": [
                                EvidenceReference(
                                    quote="We never collect or store any personal data whatsoever.",
                                    start_offset=0,
                                    end_offset=55,
                                )
                            ]
                        }
                    ),
                    analysis.findings[1].model_copy(
                        update={
                            "evidence": [
                                EvidenceReference(
                                    quote=real_quote,
                                    start_offset=0,
                                    end_offset=len(real_quote),
                                )
                            ]
                        }
                    ),
                ]
            }
        )

        resp = client.post(
            "/api/v1/analysis/score",
            json={
                "analysis": tampered.model_dump(mode="json"),
                "source_text": ext.plain_text,
                "extraction_quality_ok": True,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["safety_score"]["status"] == "insufficient_evidence"
        assert body["safety_score"]["score"] is None
        assert body["fit_score"]["status"] == "insufficient_evidence"
        assert body["fit_score"]["score"] is None
        joined = "\n".join(body["revalidation_warnings"])
        assert "Excluded finding 'Payment processing'" in joined
        assert "Excluded finding 'Targeted advertising'" in joined

    def test_rejects_empty_oversized_source_and_invalid_profile_version(self):
        ext, analysis = _sample_extraction_and_analysis()

        # Empty / whitespace source_text -> 422
        resp_empty = client.post(
            "/api/v1/analysis/score",
            json={
                "analysis": analysis.model_dump(mode="json"),
                "source_text": "   \n  ",
                "extraction_quality_ok": True,
            },
        )
        assert resp_empty.status_code == 422

        # Invalid preference profile schema_version -> 422
        bad_profile = PreferenceProfile().model_dump(mode="json")
        bad_profile["schema_version"] = 99
        resp_ver = client.post(
            "/api/v1/analysis/score",
            json={
                "analysis": analysis.model_dump(mode="json"),
                "source_text": ext.plain_text,
                "extraction_quality_ok": True,
                "preference_profile": bad_profile,
            },
        )
        assert resp_ver.status_code == 422

        # Oversized source_text -> 413
        resp_big = client.post(
            "/api/v1/analysis/score",
            json={
                "analysis": analysis.model_dump(mode="json"),
                "source_text": "a" * 200_005,
                "extraction_quality_ok": True,
            },
        )
        assert resp_big.status_code == 413

    def test_poor_extraction_quality_returns_insufficient_evidence(self):
        ext, analysis = _sample_extraction_and_analysis()
        profile = PreferenceProfile(
            entries=[
                PreferenceEntry(
                    preference_id="p-ads",
                    dimension=PreferenceDimension.TARGETED_ADVERTISING,
                    level=PreferenceLevel.STRICT,
                )
            ]
        )

        resp = client.post(
            "/api/v1/analysis/score",
            json={
                "analysis": analysis.model_dump(mode="json"),
                "source_text": ext.plain_text,
                "extraction_quality_ok": False,
                "preference_profile": profile.model_dump(mode="json"),
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["safety_score"]["status"] == "insufficient_evidence"
        assert body["safety_score"]["score"] is None
        assert body["fit_score"]["status"] == "insufficient_evidence"
        assert body["fit_score"]["score"] is None

    def test_recalculation_after_preference_edit_requires_no_llm_call(self, monkeypatch):
        monkeypatch.setenv("AI_PROVIDER", "none")
        get_settings.cache_clear()
        try:
            ext, analysis = _sample_extraction_and_analysis()
            strict_profile = PreferenceProfile(
                entries=[
                    PreferenceEntry(
                        preference_id="p-ads",
                        dimension=PreferenceDimension.TARGETED_ADVERTISING,
                        level=PreferenceLevel.STRICT,
                    )
                ]
            )
            relaxed_profile = PreferenceProfile(
                entries=[
                    PreferenceEntry(
                        preference_id="p-ads",
                        dimension=PreferenceDimension.TARGETED_ADVERTISING,
                        level=PreferenceLevel.RELAXED,
                    )
                ]
            )

            r1 = client.post(
                "/api/v1/analysis/score",
                json={
                    "analysis": analysis.model_dump(mode="json"),
                    "source_text": ext.plain_text,
                    "extraction_quality_ok": True,
                    "preference_profile": strict_profile.model_dump(mode="json"),
                },
            )
            r2 = client.post(
                "/api/v1/analysis/score",
                json={
                    "analysis": analysis.model_dump(mode="json"),
                    "source_text": ext.plain_text,
                    "extraction_quality_ok": True,
                    "preference_profile": relaxed_profile.model_dump(mode="json"),
                },
            )
            assert r1.status_code == 200 and r2.status_code == 200
            # Safety score stays identical; Fit score updates deterministically
            assert r1.json()["safety_score"] == r2.json()["safety_score"]
            assert r1.json()["fit_score"]["score"] == 0
            assert r2.json()["fit_score"]["score"] == 100
        finally:
            get_settings.cache_clear()
