"""Deterministic unit tests for M3.2 Practice Classification & Scoring Engine."""

from __future__ import annotations

from typing import Any

from app.schemas.analysis import (
    AnalysisResult,
    DataCategory,
    DisclosureStatus,
    EvidenceReference,
    FindingCategory,
    MissingInformationDisclosure,
    PolicyFinding,
    PracticeContext,
    PracticePurpose,
    PracticeStance,
    RecipientType,
)
from app.schemas.document import ExtractionResult
from app.schemas.preferences import (
    CoverageStatus,
    PreferenceDimension,
    PreferenceEntry,
    PreferenceLevel,
    PreferenceProfile,
    PreferenceScope,
    PreferenceSource,
)
from app.schemas.scoring import AlignmentResult, ScoreStatus
from app.services.ai.base import LLMProvider
from app.services.analysis.analyzer import analyze_policy
from app.services.extraction.utils import RawSection, finalize_sections
from app.services.preferences.coverage import (
    evaluate_practice_coverage,
    finding_to_policy_practice,
    practices_from_analysis,
)
from app.services.scoring import (
    calculate_personal_fit_score,
    calculate_privacy_safety_score,
    score_policy_analysis,
)


class _MockLLMProvider(LLMProvider):
    def __init__(self, response: dict[str, Any]) -> None:
        self._response = response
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
        return self._response

    async def generate_text(self, *, system_prompt: str, user_prompt: str) -> str:
        raise NotImplementedError


def _make_evidence(text: str, start: int = 0) -> EvidenceReference:
    return EvidenceReference(
        quote=text,
        start_offset=start,
        end_offset=start + len(text),
        section_id="sec-0001",
        heading="Policy",
        page=1,
        occurrence_index=0,
    )


def _make_finding(
    finding_id: str,
    category: FindingCategory,
    title: str,
    *,
    stance: PracticeStance = PracticeStance.UNCLEAR,
    disclosure_status: DisclosureStatus = DisclosureStatus.DISCLOSED,
    context: PracticeContext | None = None,
    quote: str | None = None,
) -> PolicyFinding:
    q = quote or f"Evidence text for {title}."
    return PolicyFinding(
        finding_id=finding_id,
        category=category,
        title=title,
        summary=f"Summary for {title}.",
        disclosure_status=disclosure_status,
        practice_stance=stance,
        context=context,
        evidence=[_make_evidence(q)],
    )


def _entry(
    pref_id: str,
    dimension: PreferenceDimension,
    level: PreferenceLevel | None,
    *,
    source: PreferenceSource = PreferenceSource.EXPLICIT_USER,
    scope: PreferenceScope = PreferenceScope.GENERAL,
    context: PracticeContext | None = None,
) -> PreferenceEntry:
    return PreferenceEntry(
        preference_id=pref_id,
        dimension=dimension,
        level=level,
        source=source,
        scope=scope,
        context=context,
    )


# ── Practice classification & context extraction tests ────────────────────────


class TestPracticeClassificationAndContext:
    async def test_single_llm_call_extracts_all_stances_and_grounded_context(self):
        raw = [
            RawSection(
                heading="Practices",
                page=1,
                text=(
                    "We never sell your personal information. "
                    "We send your payment card details to our payment processor to complete orders. "
                    "We share browsing activity with advertising partners for targeted ads. "
                    "We may use information to improve our services."
                ),
            )
        ]
        sections, plain_text = finalize_sections(raw)
        extraction = ExtractionResult(
            title="Store Policy",
            source_type="txt",
            total_chars=len(plain_text),
            total_pages=1,
            sections=sections,
            plain_text=plain_text,
            warnings=[],
            quality_ok=True,
        )
        provider = _MockLLMProvider(
            {
                "summary": "Mixed data practices.",
                "findings": [
                    {
                        "category": "data_sharing",
                        "title": "No sale of personal data",
                        "summary": "Explicitly refuses to sell personal data.",
                        "disclosure_status": "disclosed",
                        "practice_stance": "protective",
                        "context": {"purpose": "unspecified", "recipient": "none"},
                        "evidence": [{"quote": "We never sell your personal information."}],
                    },
                    {
                        "category": "data_sharing",
                        "title": "Payment processing",
                        "summary": "Sends payment details to complete orders.",
                        "disclosure_status": "disclosed",
                        "practice_stance": "necessary_or_standard",
                        "context": {
                            "purpose": "service_delivery",
                            "recipient": "payment_processor",
                            "data_category": "payment_billing",
                            "context_key": "payment_processing",
                        },
                        "evidence": [
                            {
                                "quote": "We send your payment card details to our payment processor to complete orders."
                            }
                        ],
                    },
                    {
                        "category": "cookies_tracking",
                        "title": "Targeted advertising",
                        "summary": "Shares browsing data with ad partners.",
                        "disclosure_status": "disclosed",
                        "practice_stance": "intrusive_or_broad",
                        "context": {
                            "purpose": "advertising",
                            "recipient": "advertising_partner",
                            "data_category": "usage_browsing",
                        },
                        "evidence": [
                            {
                                "quote": "We share browsing activity with advertising partners for targeted ads."
                            }
                        ],
                    },
                    {
                        "category": "data_use",
                        "title": "Vague service improvement",
                        "summary": "Vague improvement statement.",
                        "disclosure_status": "vague_or_ambiguous",
                        "practice_stance": "unclear",
                        "evidence": [{"quote": "We may use information to improve our services."}],
                    },
                    {
                        "category": "security",
                        "title": "Fabricated security finding",
                        "summary": "Should be dropped and excluded from scoring.",
                        "disclosure_status": "disclosed",
                        "practice_stance": "protective",
                        "evidence": [{"quote": "Nonexistent security quotation."}],
                    },
                ],
                "missing_disclosures": [],
                "warnings": [],
            }
        )

        result = await analyze_policy(extraction, provider)

        # Exactly one LLM call is made; fabricated finding is dropped.
        assert len(provider.calls) == 1
        assert len(result.findings) == 4
        assert [f.practice_stance for f in result.findings] == [
            PracticeStance.PROTECTIVE,
            PracticeStance.NECESSARY_OR_STANDARD,
            PracticeStance.INTRUSIVE_OR_BROAD,
            PracticeStance.UNCLEAR,
        ]
        assert result.findings[1].context is not None
        assert result.findings[1].context.purpose == PracticePurpose.SERVICE_DELIVERY
        assert result.findings[1].context.recipient == RecipientType.PAYMENT_PROCESSOR
        assert result.findings[3].context is None

    async def test_backwards_compatibility_when_model_omits_stance_and_context(self):
        sections, plain_text = finalize_sections(
            [RawSection(heading="Collection", page=1, text="We collect your email address.")]
        )
        extraction = ExtractionResult(
            source_type="txt",
            total_chars=len(plain_text),
            sections=sections,
            plain_text=plain_text,
            quality_ok=True,
        )
        provider = _MockLLMProvider(
            {
                "summary": "Collects email.",
                "findings": [
                    {
                        "category": "data_collection",
                        "title": "Email collection",
                        "summary": "Collects email.",
                        "disclosure_status": "disclosed",
                        "evidence": [{"quote": "We collect your email address."}],
                    }
                ],
                "missing_disclosures": [],
                "warnings": [],
            }
        )

        result = await analyze_policy(extraction, provider)
        assert result.findings[0].practice_stance == PracticeStance.UNCLEAR
        assert result.findings[0].context is None

    def test_distinguishes_location_tracking_for_navigation_vs_advertising_and_functional_cookies(self):
        nav_location = _make_finding(
            "f1",
            FindingCategory.COOKIES_TRACKING,
            "GPS location for turn-by-turn navigation",
            stance=PracticeStance.NECESSARY_OR_STANDARD,
            context=PracticeContext(
                purpose=PracticePurpose.SERVICE_DELIVERY,
                data_category=DataCategory.LOCATION_DEVICE,
            ),
        )
        ad_location = _make_finding(
            "f2",
            FindingCategory.COOKIES_TRACKING,
            "Location history for behavioural ads",
            stance=PracticeStance.INTRUSIVE_OR_BROAD,
            context=PracticeContext(
                purpose=PracticePurpose.BEHAVIOURAL_ADVERTISING,
                recipient=RecipientType.ADVERTISING_PARTNER,
                data_category=DataCategory.LOCATION_DEVICE,
            ),
        )
        session_cookie = _make_finding(
            "f3",
            FindingCategory.COOKIES_TRACKING,
            "Essential login session cookie",
            stance=PracticeStance.NECESSARY_OR_STANDARD,
            context=PracticeContext(
                purpose=PracticePurpose.ESSENTIAL_SERVICE,
                data_category=DataCategory.ACCOUNT_CONTACT,
            ),
        )

        p_nav = finding_to_policy_practice(nav_location)
        p_ad = finding_to_policy_practice(ad_location)
        p_cookie = finding_to_policy_practice(session_cookie)

        assert p_nav.dimension == PreferenceDimension.LOCATION_DEVICE_TRACKING
        assert p_ad.dimension == PreferenceDimension.LOCATION_DEVICE_TRACKING
        assert p_cookie.dimension == PreferenceDimension.DATA_COLLECTION

        # Profile accepting location ONLY for navigation should reuse on p_nav,
        # and propose targeted clarification on p_ad.
        profile = PreferenceProfile(
            entries=[
                _entry(
                    "loc-nav",
                    PreferenceDimension.LOCATION_DEVICE_TRACKING,
                    PreferenceLevel.RELAXED,
                    scope=PreferenceScope.CONTEXTUAL,
                    context=PracticeContext(
                        purpose=PracticePurpose.SERVICE_DELIVERY,
                        data_category=DataCategory.LOCATION_DEVICE,
                    ),
                )
            ]
        )
        assert evaluate_practice_coverage(profile, p_nav).coverage_status == CoverageStatus.COVERED_BY_CONTEXTUAL
        assert evaluate_practice_coverage(profile, p_ad).coverage_status == CoverageStatus.MATERIAL_NEW_VARIATION

    def test_practices_from_analysis_preserves_missing_context_as_none(self):
        legacy_analysis = AnalysisResult(
            summary="Legacy finding without M3.2 fields.",
            findings=[
                PolicyFinding(
                    finding_id="find-0001",
                    category=FindingCategory.DATA_RETENTION,
                    title="Retention policy",
                    summary="Retains records.",
                    disclosure_status=DisclosureStatus.DISCLOSED,
                    evidence=[_make_evidence("We retain records.")],
                )
            ],
        )
        practices = practices_from_analysis(legacy_analysis)
        assert len(practices) == 1
        assert practices[0].dimension == PreferenceDimension.DATA_RETENTION
        assert practices[0].context is None


# ── Privacy Safety Score tests ────────────────────────────────────────────────


class TestPrivacySafetyScore:
    def test_ordering_across_stances_and_determinism(self):
        protective = AnalysisResult(
            summary="Protective.",
            findings=[
                _make_finding("f1", FindingCategory.DATA_SHARING, "Never sells", stance=PracticeStance.PROTECTIVE)
            ],
        )
        standard = AnalysisResult(
            summary="Standard.",
            findings=[
                _make_finding("f1", FindingCategory.DATA_SHARING, "Payment vendor", stance=PracticeStance.NECESSARY_OR_STANDARD)
            ],
        )
        unclear = AnalysisResult(
            summary="Unclear.",
            findings=[
                _make_finding("f1", FindingCategory.DATA_SHARING, "Trusted partners", stance=PracticeStance.UNCLEAR)
            ],
        )
        intrusive = AnalysisResult(
            summary="Intrusive.",
            findings=[
                _make_finding("f1", FindingCategory.DATA_SHARING, "Sells data", stance=PracticeStance.INTRUSIVE_OR_BROAD)
            ],
        )

        s_prot = calculate_privacy_safety_score(protective)
        s_std = calculate_privacy_safety_score(standard)
        s_unc = calculate_privacy_safety_score(unclear)
        s_int = calculate_privacy_safety_score(intrusive)

        assert s_prot.status == ScoreStatus.COMPUTED
        assert s_prot.score == 100
        assert s_std.score == 72
        assert s_unc.score == 40
        assert s_int.score == 15
        assert s_prot.score > s_std.score > s_unc.score > s_int.score

        # Deterministic repeatability
        assert calculate_privacy_safety_score(standard) == s_std

    def test_clarity_penalties_and_transparent_intrusive_remains_low(self):
        clear_intrusive = AnalysisResult(
            summary="Clearly sells data.",
            findings=[
                _make_finding(
                    "f1",
                    FindingCategory.DATA_SHARING,
                    "Sells data transparently",
                    stance=PracticeStance.INTRUSIVE_OR_BROAD,
                    disclosure_status=DisclosureStatus.DISCLOSED,
                )
            ],
        )
        vague_protective = AnalysisResult(
            summary="Vague protection claim.",
            findings=[
                _make_finding(
                    "f1",
                    FindingCategory.SECURITY,
                    "Industry standard security",
                    stance=PracticeStance.PROTECTIVE,
                    disclosure_status=DisclosureStatus.VAGUE_OR_AMBIGUOUS,
                )
            ],
        )
        clear_protective = AnalysisResult(
            summary="Clear protection claim.",
            findings=[
                _make_finding(
                    "f1",
                    FindingCategory.SECURITY,
                    "AES-256 encryption",
                    stance=PracticeStance.PROTECTIVE,
                    disclosure_status=DisclosureStatus.DISCLOSED,
                )
            ],
        )

        r_clear_intrusive = calculate_privacy_safety_score(clear_intrusive)
        r_vague_prot = calculate_privacy_safety_score(vague_protective)
        r_clear_prot = calculate_privacy_safety_score(clear_protective)

        # Transparency must NOT make an intrusive practice score well
        assert r_clear_intrusive.score is not None and r_clear_intrusive.score <= 20
        # Vague protective claim is penalized relative to clear protective claim
        assert r_vague_prot.score < r_clear_prot.score

    def test_missing_disclosures_apply_transparency_penalty_without_assuming_intrusion(self):
        base = AnalysisResult(
            summary="Has encryption.",
            findings=[
                _make_finding(
                    "f1",
                    FindingCategory.SECURITY,
                    "TLS encryption",
                    stance=PracticeStance.PROTECTIVE,
                )
            ],
        )
        with_missing = AnalysisResult(
            summary="Has encryption, omits retention.",
            findings=base.findings,
            missing_disclosures=[
                MissingInformationDisclosure(
                    category=FindingCategory.DATA_RETENTION,
                    topic="Retention timeframe",
                    description="No deletion schedule provided.",
                    status=DisclosureStatus.NOT_MENTIONED,
                )
            ],
        )

        s_base = calculate_privacy_safety_score(base)
        s_missing = calculate_privacy_safety_score(with_missing)
        assert s_missing.score < s_base.score
        assert "data_retention" in s_missing.evaluated_dimensions
        missing_factor = next(f for f in s_missing.factors if f.dimension == "data_retention")
        assert missing_factor.points_awarded > 0  # transparency penalty, not zeroed as proven intrusion
        assert "absence of disclosure" in missing_factor.explanation.lower()

    def test_category_weights_weight_sharing_above_transfers(self):
        intrusive_sharing_good_transfers = AnalysisResult(
            summary="Intrusive sharing, protective transfers.",
            findings=[
                _make_finding("f1", FindingCategory.DATA_SHARING, "Sells data", stance=PracticeStance.INTRUSIVE_OR_BROAD),
                _make_finding("f2", FindingCategory.INTERNATIONAL_TRANSFERS, "SCC safeguards", stance=PracticeStance.PROTECTIVE),
            ],
        )
        protective_sharing_intrusive_transfers = AnalysisResult(
            summary="Protective sharing, intrusive transfers.",
            findings=[
                _make_finding("f1", FindingCategory.DATA_SHARING, "Never sells", stance=PracticeStance.PROTECTIVE),
                _make_finding("f2", FindingCategory.INTERNATIONAL_TRANSFERS, "Unrestricted transfers", stance=PracticeStance.INTRUSIVE_OR_BROAD),
            ],
        )

        s1 = calculate_privacy_safety_score(intrusive_sharing_good_transfers)
        s2 = calculate_privacy_safety_score(protective_sharing_intrusive_transfers)
        assert s1.score < s2.score

    def test_guardrails_return_null_score_for_empty_unverified_or_poor_quality(self):
        empty = AnalysisResult(summary="No findings.", findings=[])
        unverified_only = AnalysisResult(
            summary="Unverified finding.",
            findings=[
                PolicyFinding(
                    finding_id="f1",
                    category=FindingCategory.SECURITY,
                    title="Unverified",
                    summary="No quote.",
                    disclosure_status=DisclosureStatus.DISCLOSED,
                    practice_stance=PracticeStance.PROTECTIVE,
                    evidence=[],
                )
            ],
        )
        all_uncertain = AnalysisResult(
            summary="Uncertain.",
            findings=[
                _make_finding(
                    "f1",
                    FindingCategory.DATA_USE,
                    "Unclear usage",
                    stance=PracticeStance.UNCLEAR,
                    disclosure_status=DisclosureStatus.UNCERTAIN,
                )
            ],
        )
        valid = AnalysisResult(
            summary="Valid.",
            findings=[
                _make_finding("f1", FindingCategory.SECURITY, "TLS", stance=PracticeStance.PROTECTIVE)
            ],
        )

        for bad in (empty, unverified_only, all_uncertain):
            res = calculate_privacy_safety_score(bad)
            assert res.score is None
            assert res.status == ScoreStatus.INSUFFICIENT_EVIDENCE

        poor_quality = calculate_privacy_safety_score(valid, extraction_quality_ok=False)
        assert poor_quality.score is None
        assert poor_quality.status == ScoreStatus.INSUFFICIENT_EVIDENCE


# ── Personal Privacy Fit Score tests ──────────────────────────────────────────


class TestPersonalPrivacyFitScore:
    def test_aligned_conflicting_and_partial_practices(self):
        analysis = AnalysisResult(
            summary="Payment processing, targeted ads, vague location.",
            findings=[
                _make_finding(
                    "find-pay",
                    FindingCategory.DATA_SHARING,
                    "Payment processing",
                    stance=PracticeStance.NECESSARY_OR_STANDARD,
                    context=PracticeContext(
                        purpose=PracticePurpose.SERVICE_DELIVERY,
                        recipient=RecipientType.PAYMENT_PROCESSOR,
                    ),
                ),
                _make_finding(
                    "find-ads",
                    FindingCategory.COOKIES_TRACKING,
                    "Targeted advertising",
                    stance=PracticeStance.INTRUSIVE_OR_BROAD,
                    context=PracticeContext(
                        purpose=PracticePurpose.ADVERTISING,
                        recipient=RecipientType.ADVERTISING_PARTNER,
                        data_category=DataCategory.USAGE_BROWSING,
                    ),
                ),
                _make_finding(
                    "find-loc",
                    FindingCategory.DATA_COLLECTION,
                    "Vague location collection",
                    stance=PracticeStance.UNCLEAR,
                    disclosure_status=DisclosureStatus.VAGUE_OR_AMBIGUOUS,
                    context=PracticeContext(data_category=DataCategory.LOCATION_DEVICE),
                ),
            ],
        )
        profile = PreferenceProfile(
            entries=[
                _entry("p-share", PreferenceDimension.THIRD_PARTY_SHARING, PreferenceLevel.BALANCED),
                _entry("p-ads", PreferenceDimension.TARGETED_ADVERTISING, PreferenceLevel.STRICT),
                _entry("p-loc", PreferenceDimension.LOCATION_DEVICE_TRACKING, PreferenceLevel.STRICT),
            ]
        )

        fit = calculate_personal_fit_score(analysis, profile)
        assert fit.status == ScoreStatus.COMPUTED
        by_dim = {f.dimension: f for f in fit.factors}

        assert by_dim["third_party_sharing"].alignment == AlignmentResult.ALIGNED
        assert by_dim["third_party_sharing"].finding_ids == ["find-pay"]
        assert by_dim["targeted_advertising"].alignment == AlignmentResult.CONFLICT
        assert by_dim["targeted_advertising"].finding_ids == ["find-ads"]
        assert by_dim["location_device_tracking"].alignment == AlignmentResult.PARTIAL_OR_UNCLEAR
        assert by_dim["location_device_tracking"].finding_ids == ["find-loc"]

        # Exact verified evidence references preserved without mutation
        assert by_dim["targeted_advertising"].evidence[0] == analysis.findings[1].evidence[0]

    def test_poor_safety_policy_can_still_align_with_relaxed_preference_and_stay_separate(self):
        analysis = AnalysisResult(
            summary="Uses behavioural advertising.",
            findings=[
                _make_finding(
                    "find-ads",
                    FindingCategory.COOKIES_TRACKING,
                    "Behavioural ads",
                    stance=PracticeStance.INTRUSIVE_OR_BROAD,
                    context=PracticeContext(
                        purpose=PracticePurpose.BEHAVIOURAL_ADVERTISING,
                        recipient=RecipientType.ADVERTISING_PARTNER,
                    ),
                )
            ],
        )
        relaxed_profile = PreferenceProfile(
            entries=[
                _entry("p-ads", PreferenceDimension.TARGETED_ADVERTISING, PreferenceLevel.RELAXED)
            ]
        )

        combined = score_policy_analysis(analysis, relaxed_profile)
        assert combined.safety_score.score == 15
        assert combined.fit_score is not None
        assert combined.fit_score.score == 100
        ads_factor = next(
            f for f in combined.fit_score.factors if f.dimension == "targeted_advertising"
        )
        assert ads_factor.alignment == AlignmentResult.ALIGNED

    def test_contextual_location_navigation_vs_behavioural_advertising_triggers_conflict(self):
        ad_location_analysis = AnalysisResult(
            summary="Uses location for behavioural advertising.",
            findings=[
                _make_finding(
                    "find-loc-ad",
                    FindingCategory.COOKIES_TRACKING,
                    "Location for behavioural ads",
                    stance=PracticeStance.INTRUSIVE_OR_BROAD,
                    context=PracticeContext(
                        purpose=PracticePurpose.BEHAVIOURAL_ADVERTISING,
                        recipient=RecipientType.ADVERTISING_PARTNER,
                        data_category=DataCategory.LOCATION_DEVICE,
                    ),
                )
            ],
        )
        nav_only_profile = PreferenceProfile(
            entries=[
                _entry(
                    "p-loc-nav",
                    PreferenceDimension.LOCATION_DEVICE_TRACKING,
                    PreferenceLevel.RELAXED,
                    source=PreferenceSource.POLICY_CLARIFICATION,
                    scope=PreferenceScope.CONTEXTUAL,
                    context=PracticeContext(
                        purpose=PracticePurpose.SERVICE_DELIVERY,
                        data_category=DataCategory.LOCATION_DEVICE,
                    ),
                )
            ]
        )

        fit = calculate_personal_fit_score(ad_location_analysis, nav_only_profile)
        assert fit.status == ScoreStatus.COMPUTED
        assert fit.score == 0
        loc_factor = next(f for f in fit.factors if f.dimension == "location_device_tracking")
        assert loc_factor.alignment == AlignmentResult.CONFLICT
        assert fit.coverage_report is not None
        assert len(fit.coverage_report.proposed_questions) == 1

    def test_unanswered_unsure_and_inferred_excluded_and_no_answers_returns_unanswered(self):
        analysis = AnalysisResult(
            summary="Collects email and shares for ads.",
            findings=[
                _make_finding(
                    "f1",
                    FindingCategory.DATA_COLLECTION,
                    "Collects email",
                    stance=PracticeStance.NECESSARY_OR_STANDARD,
                ),
                _make_finding(
                    "f2",
                    FindingCategory.COOKIES_TRACKING,
                    "Targeted ads",
                    stance=PracticeStance.INTRUSIVE_OR_BROAD,
                ),
            ],
        )

        # Profile with only unanswered, unsure, and suggested_inferred -> UNANSWERED (score=None)
        non_auth_profile = PreferenceProfile(
            entries=[
                _entry("p1", PreferenceDimension.DATA_COLLECTION, None),
                _entry("p2", PreferenceDimension.TARGETED_ADVERTISING, PreferenceLevel.UNSURE),
                _entry(
                    "p3",
                    PreferenceDimension.DATA_RETENTION,
                    PreferenceLevel.RELAXED,
                    source=PreferenceSource.SUGGESTED_INFERRED,
                ),
            ]
        )
        fit_empty = calculate_personal_fit_score(analysis, non_auth_profile)
        assert fit_empty.score is None
        assert fit_empty.status == ScoreStatus.UNANSWERED
        assert "at least one" in fit_empty.explanation.lower()

        # Adding ONE authoritative answer scores ONLY that answered dimension
        partial_profile = PreferenceProfile(
            entries=[
                _entry("p1", PreferenceDimension.DATA_COLLECTION, PreferenceLevel.BALANCED),
                _entry("p2", PreferenceDimension.TARGETED_ADVERTISING, PreferenceLevel.UNSURE),
            ]
        )
        fit_partial = calculate_personal_fit_score(analysis, partial_profile)
        assert fit_partial.status == ScoreStatus.COMPUTED
        assert fit_partial.evaluated_dimensions == ["data_collection"]
        assert "targeted_advertising" in fit_partial.skipped_dimensions
        assert fit_partial.score == 100

    def test_multiple_findings_in_same_dimension_conflict_dominates_and_recalculates_without_llm(self):
        analysis = AnalysisResult(
            summary="Shares both with payment processor and ad brokers.",
            findings=[
                _make_finding(
                    "find-1",
                    FindingCategory.DATA_SHARING,
                    "Payment processor",
                    stance=PracticeStance.NECESSARY_OR_STANDARD,
                    context=PracticeContext(
                        purpose=PracticePurpose.SERVICE_DELIVERY,
                        recipient=RecipientType.PAYMENT_PROCESSOR,
                    ),
                    quote="Shares payment details with Stripe.",
                ),
                _make_finding(
                    "find-2",
                    FindingCategory.DATA_SHARING,
                    "Advertising partner sharing",
                    stance=PracticeStance.INTRUSIVE_OR_BROAD,
                    context=PracticeContext(
                        purpose=PracticePurpose.ADVERTISING,
                        recipient=RecipientType.ADVERTISING_PARTNER,
                    ),
                    quote="Shares browsing logs with advertising partners.",
                ),
            ],
        )
        balanced = PreferenceProfile(
            entries=[
                _entry("p1", PreferenceDimension.THIRD_PARTY_SHARING, PreferenceLevel.BALANCED)
            ]
        )
        relaxed = PreferenceProfile(
            entries=[
                _entry("p1", PreferenceDimension.THIRD_PARTY_SHARING, PreferenceLevel.RELAXED)
            ]
        )

        fit_balanced = calculate_personal_fit_score(analysis, balanced)
        factor = next(f for f in fit_balanced.factors if f.dimension == "third_party_sharing")
        assert factor.alignment == AlignmentResult.CONFLICT
        assert factor.finding_ids == ["find-1", "find-2"]
        assert len(factor.evidence) == 2

        # Deterministic recalculation with updated preference requires no Gemini call
        fit_relaxed = calculate_personal_fit_score(analysis, relaxed)
        assert fit_relaxed.score is not None
        assert fit_balanced.score < fit_relaxed.score
