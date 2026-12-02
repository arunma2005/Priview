"""Deterministic unit tests for M3.1 Privacy Preference Foundation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.schemas.analysis import (
    AnalysisResult,
    DisclosureStatus,
    EvidenceReference,
    FindingCategory,
    PolicyFinding,
)
from app.schemas.preferences import (
    ADVANCED_PREFERENCE_DIMENSIONS,
    CORE_PREFERENCE_DIMENSIONS,
    PREFERENCE_SCHEMA_VERSION,
    CoverageStatus,
    DataCategory,
    PolicyPractice,
    PracticeContext,
    PracticePurpose,
    PreferenceDimension,
    PreferenceEntry,
    PreferenceLevel,
    PreferenceProfile,
    PreferenceScope,
    PreferenceSource,
    RecipientType,
)
from app.services.preferences.coverage import (
    evaluate_policy_coverage,
    evaluate_practice_coverage,
    finding_to_policy_practice,
    practices_from_analysis,
)


def _entry(
    pref_id: str,
    dimension: PreferenceDimension,
    level: PreferenceLevel | None,
    *,
    source: PreferenceSource = PreferenceSource.EXPLICIT_USER,
    scope: PreferenceScope = PreferenceScope.GENERAL,
    context: PracticeContext | None = None,
    updated_at: datetime | None = None,
) -> PreferenceEntry:
    return PreferenceEntry(
        preference_id=pref_id,
        dimension=dimension,
        level=level,
        source=source,
        scope=scope,
        context=context,
        updated_at=updated_at or datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc),
    )


class TestPreferenceProfileSchemas:
    def test_versioned_profile_validation_and_roundtrip(self):
        profile = PreferenceProfile(
            profile_id="user-local-1",
            entries=[
                _entry(
                    "pref-ads",
                    PreferenceDimension.TARGETED_ADVERTISING,
                    PreferenceLevel.STRICT,
                    source=PreferenceSource.CONFIRMED_PRESET,
                ),
                _entry(
                    "pref-loc-delivery",
                    PreferenceDimension.LOCATION_DEVICE_TRACKING,
                    PreferenceLevel.RELAXED,
                    source=PreferenceSource.POLICY_CLARIFICATION,
                    scope=PreferenceScope.CONTEXTUAL,
                    context=PracticeContext(
                        purpose=PracticePurpose.ORDER_FULFILMENT,
                        recipient=RecipientType.ESSENTIAL_PROCESSORS,
                        data_category=DataCategory.LOCATION_DEVICE,
                    ),
                ),
            ],
        )

        assert profile.schema_version == PREFERENCE_SCHEMA_VERSION
        assert profile.created_at.tzinfo is not None
        assert profile.updated_at.tzinfo is not None
        assert len(CORE_PREFERENCE_DIMENSIONS) == 6
        assert len(ADVANCED_PREFERENCE_DIMENSIONS) == 2

        dumped = profile.model_dump()
        restored = PreferenceProfile.model_validate(dumped)
        assert restored.profile_id == "user-local-1"
        assert len(restored.entries) == 2

    def test_rejects_unsupported_schema_version_and_duplicate_ids(self):
        with pytest.raises(ValidationError, match="Unsupported PreferenceProfile schema_version"):
            PreferenceProfile(schema_version=99)

        with pytest.raises(ValidationError, match="Duplicate preference_id"):
            PreferenceProfile(
                entries=[
                    _entry("dup-1", PreferenceDimension.DATA_COLLECTION, PreferenceLevel.STRICT),
                    _entry("dup-1", PreferenceDimension.DATA_RETENTION, PreferenceLevel.BALANCED),
                ]
            )

    def test_rejects_invalid_scope_and_context_combinations(self):
        with pytest.raises(ValidationError, match="Contextual preferences"):
            _entry(
                "bad-ctx",
                PreferenceDimension.THIRD_PARTY_SHARING,
                PreferenceLevel.BALANCED,
                scope=PreferenceScope.CONTEXTUAL,
                context=None,
            )

        with pytest.raises(ValidationError, match="General preferences"):
            _entry(
                "bad-gen",
                PreferenceDimension.THIRD_PARTY_SHARING,
                PreferenceLevel.BALANCED,
                scope=PreferenceScope.GENERAL,
                context=PracticeContext(purpose=PracticePurpose.ADVERTISING),
            )

    def test_unanswered_unsure_and_inferred_entries_never_imply_consent(self):
        unanswered = _entry("p1", PreferenceDimension.THIRD_PARTY_SHARING, None)
        unsure = _entry("p2", PreferenceDimension.THIRD_PARTY_SHARING, PreferenceLevel.UNSURE)
        inferred_relaxed = _entry(
            "p3",
            PreferenceDimension.THIRD_PARTY_SHARING,
            PreferenceLevel.RELAXED,
            source=PreferenceSource.SUGGESTED_INFERRED,
        )

        for entry in (unanswered, unsure, inferred_relaxed):
            assert entry.is_authoritative is False
            assert entry.allows_unrestricted_use() is False


class TestPreferenceReuseAndCoverage:
    def test_reuses_strict_targeted_advertising_preference_without_question(self):
        profile = PreferenceProfile(
            entries=[
                _entry(
                    "pref-ads",
                    PreferenceDimension.TARGETED_ADVERTISING,
                    PreferenceLevel.STRICT,
                )
            ]
        )
        practice = PolicyPractice(
            practice_id="find-0001",
            title="Shares browsing data with ad partners",
            dimension=PreferenceDimension.TARGETED_ADVERTISING,
            context=PracticeContext(
                purpose=PracticePurpose.ADVERTISING,
                recipient=RecipientType.ADVERTISING_PARTNERS,
                data_category=DataCategory.USAGE_BROWSING,
            ),
        )

        res = evaluate_practice_coverage(profile, practice)
        assert res.coverage_status == CoverageStatus.COVERED_BY_GENERAL
        assert res.is_covered is True
        assert res.matched_preference is not None
        assert res.matched_preference.preference_id == "pref-ads"
        assert res.needs_follow_up is False
        assert res.follow_up_question is None

    def test_reuses_balanced_third_party_sharing_for_payment_and_delivery_processors(self):
        profile = PreferenceProfile(
            entries=[
                _entry(
                    "pref-sharing",
                    PreferenceDimension.THIRD_PARTY_SHARING,
                    PreferenceLevel.BALANCED,
                )
            ]
        )
        practice = PolicyPractice(
            practice_id="find-0002",
            title="Shares details with payment and delivery processors",
            dimension=PreferenceDimension.THIRD_PARTY_SHARING,
            context=PracticeContext(
                purpose=PracticePurpose.ORDER_FULFILMENT,
                recipient=RecipientType.ESSENTIAL_PROCESSORS,
                data_category=DataCategory.PAYMENT_BILLING,
            ),
        )

        res = evaluate_practice_coverage(profile, practice)
        assert res.coverage_status == CoverageStatus.COVERED_BY_GENERAL
        assert res.is_covered is True
        assert res.needs_follow_up is False
        assert res.follow_up_question is None

    def test_detects_materially_different_purpose_on_location_tracking(self):
        # Existing preference allows location sharing only for essential delivery.
        profile = PreferenceProfile(
            entries=[
                _entry(
                    "pref-loc-delivery",
                    PreferenceDimension.LOCATION_DEVICE_TRACKING,
                    PreferenceLevel.RELAXED,
                    source=PreferenceSource.POLICY_CLARIFICATION,
                    scope=PreferenceScope.CONTEXTUAL,
                    context=PracticeContext(
                        purpose=PracticePurpose.ORDER_FULFILMENT,
                        recipient=RecipientType.ESSENTIAL_PROCESSORS,
                        data_category=DataCategory.LOCATION_DEVICE,
                    ),
                )
            ]
        )
        ad_location_practice = PolicyPractice(
            practice_id="find-0003",
            title="Uses location history for cross-platform advertising",
            dimension=PreferenceDimension.LOCATION_DEVICE_TRACKING,
            context=PracticeContext(
                purpose=PracticePurpose.ADVERTISING,
                recipient=RecipientType.ADVERTISING_PARTNERS,
                data_category=DataCategory.LOCATION_DEVICE,
            ),
        )

        res = evaluate_practice_coverage(profile, ad_location_practice)
        assert res.coverage_status == CoverageStatus.MATERIAL_NEW_VARIATION
        assert res.is_covered is False
        assert res.matched_preference is None
        assert res.needs_follow_up is True
        assert res.follow_up_question is not None
        assert res.follow_up_question.scope == PreferenceScope.CONTEXTUAL
        assert res.follow_up_question.suggested_context == ad_location_practice.context

    def test_balanced_general_preference_flags_commercial_escalation_as_new_variation(self):
        profile = PreferenceProfile(
            entries=[
                _entry(
                    "pref-sharing",
                    PreferenceDimension.THIRD_PARTY_SHARING,
                    PreferenceLevel.BALANCED,
                )
            ]
        )
        broker_practice = PolicyPractice(
            practice_id="find-0004",
            title="Sells user data to data brokers",
            dimension=PreferenceDimension.THIRD_PARTY_SHARING,
            context=PracticeContext(
                purpose=PracticePurpose.DATA_BROKERAGE,
                recipient=RecipientType.DATA_BROKERS,
            ),
        )

        res = evaluate_practice_coverage(profile, broker_practice)
        assert res.coverage_status == CoverageStatus.MATERIAL_NEW_VARIATION
        assert res.is_covered is False
        assert res.needs_follow_up is True
        assert res.follow_up_question is not None
        assert res.follow_up_question.scope == PreferenceScope.CONTEXTUAL

    def test_general_and_contextual_preferences_coexist_without_overwriting(self):
        general_strict = _entry(
            "pref-loc-general",
            PreferenceDimension.LOCATION_DEVICE_TRACKING,
            PreferenceLevel.STRICT,
            scope=PreferenceScope.GENERAL,
        )
        delivery_exception = _entry(
            "pref-loc-delivery",
            PreferenceDimension.LOCATION_DEVICE_TRACKING,
            PreferenceLevel.RELAXED,
            source=PreferenceSource.POLICY_CLARIFICATION,
            scope=PreferenceScope.CONTEXTUAL,
            context=PracticeContext(
                purpose=PracticePurpose.ORDER_FULFILMENT,
                recipient=RecipientType.ESSENTIAL_PROCESSORS,
            ),
        )
        profile = PreferenceProfile(entries=[general_strict, delivery_exception])

        delivery_practice = PolicyPractice(
            practice_id="p-delivery",
            title="Location shared with delivery couriers",
            dimension=PreferenceDimension.LOCATION_DEVICE_TRACKING,
            context=PracticeContext(
                purpose=PracticePurpose.ORDER_FULFILMENT,
                recipient=RecipientType.ESSENTIAL_PROCESSORS,
                data_category=DataCategory.LOCATION_DEVICE,
            ),
        )
        analytics_practice = PolicyPractice(
            practice_id="p-analytics",
            title="Location shared with analytics vendors",
            dimension=PreferenceDimension.LOCATION_DEVICE_TRACKING,
            context=PracticeContext(
                purpose=PracticePurpose.ANALYTICS,
                recipient=RecipientType.ANALYTICS_PARTNERS,
            ),
        )

        res_delivery = evaluate_practice_coverage(profile, delivery_practice)
        res_analytics = evaluate_practice_coverage(profile, analytics_practice)

        assert res_delivery.coverage_status == CoverageStatus.COVERED_BY_CONTEXTUAL
        assert res_delivery.matched_preference is not None
        assert res_delivery.matched_preference.preference_id == "pref-loc-delivery"
        assert res_delivery.matched_preference.level == PreferenceLevel.RELAXED

        assert res_analytics.coverage_status == CoverageStatus.COVERED_BY_GENERAL
        assert res_analytics.matched_preference is not None
        assert res_analytics.matched_preference.preference_id == "pref-loc-general"
        assert res_analytics.matched_preference.level == PreferenceLevel.STRICT

    def test_unanswered_unsure_and_suggested_inferred_never_cover_practices(self):
        practice = PolicyPractice(
            practice_id="find-ret",
            title="Retains account data for 5 years",
            dimension=PreferenceDimension.DATA_RETENTION,
        )

        # 1. Missing entry (unanswered)
        empty_profile = PreferenceProfile(entries=[])
        res_empty = evaluate_practice_coverage(empty_profile, practice)
        assert res_empty.coverage_status == CoverageStatus.UNANSWERED
        assert res_empty.is_covered is False
        assert res_empty.matched_preference is None
        assert res_empty.needs_follow_up is True

        # 2. Explicitly marked unsure -> not treated as consent
        unsure_profile = PreferenceProfile(
            entries=[
                _entry("pref-ret", PreferenceDimension.DATA_RETENTION, PreferenceLevel.UNSURE)
            ]
        )
        res_unsure = evaluate_practice_coverage(unsure_profile, practice)
        assert res_unsure.coverage_status == CoverageStatus.UNANSWERED
        assert res_unsure.is_covered is False
        assert res_unsure.matched_preference is None
        assert "unsure" in res_unsure.reason.lower()

        # 3. Unconfirmed suggested_inferred -> never treated as authoritative user choice
        inferred_profile = PreferenceProfile(
            entries=[
                _entry(
                    "pref-inferred",
                    PreferenceDimension.DATA_RETENTION,
                    PreferenceLevel.RELAXED,
                    source=PreferenceSource.SUGGESTED_INFERRED,
                )
            ]
        )
        res_inferred = evaluate_practice_coverage(inferred_profile, practice)
        assert res_inferred.coverage_status == CoverageStatus.UNANSWERED
        assert res_inferred.is_covered is False
        assert res_inferred.matched_preference is None
        assert "confirmation" in res_inferred.reason.lower()

    def test_multiple_preferences_in_same_dimension_selects_most_specific_and_latest(self):
        older = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
        newer = older + timedelta(hours=2)

        profile = PreferenceProfile(
            entries=[
                _entry(
                    "gen-old",
                    PreferenceDimension.THIRD_PARTY_SHARING,
                    PreferenceLevel.STRICT,
                    updated_at=older,
                ),
                _entry(
                    "gen-new",
                    PreferenceDimension.THIRD_PARTY_SHARING,
                    PreferenceLevel.BALANCED,
                    updated_at=newer,
                ),
                _entry(
                    "ctx-broad",
                    PreferenceDimension.THIRD_PARTY_SHARING,
                    PreferenceLevel.BALANCED,
                    scope=PreferenceScope.CONTEXTUAL,
                    context=PracticeContext(purpose=PracticePurpose.ANALYTICS),
                    updated_at=older,
                ),
                _entry(
                    "ctx-specific",
                    PreferenceDimension.THIRD_PARTY_SHARING,
                    PreferenceLevel.STRICT,
                    scope=PreferenceScope.CONTEXTUAL,
                    context=PracticeContext(
                        purpose=PracticePurpose.ANALYTICS,
                        recipient=RecipientType.ANALYTICS_PARTNERS,
                        data_category=DataCategory.USAGE_BROWSING,
                    ),
                    updated_at=older,
                ),
            ]
        )

        # Matches more specific contextual entry over partial contextual entry
        specific_practice = PolicyPractice(
            practice_id="p1",
            title="Shares browsing analytics with analytics partners",
            dimension=PreferenceDimension.THIRD_PARTY_SHARING,
            context=PracticeContext(
                purpose=PracticePurpose.ANALYTICS,
                recipient=RecipientType.ANALYTICS_PARTNERS,
                data_category=DataCategory.USAGE_BROWSING,
            ),
        )
        res1 = evaluate_practice_coverage(profile, specific_practice)
        assert res1.matched_preference is not None
        assert res1.matched_preference.preference_id == "ctx-specific"

        # Falls back to latest general entry ("gen-new") for non-matching context
        essential_practice = PolicyPractice(
            practice_id="p2",
            title="Shares billing with payment processors",
            dimension=PreferenceDimension.THIRD_PARTY_SHARING,
            context=PracticeContext(
                purpose=PracticePurpose.ORDER_FULFILMENT,
                recipient=RecipientType.ESSENTIAL_PROCESSORS,
            ),
        )
        res2 = evaluate_practice_coverage(profile, essential_practice)
        assert res2.matched_preference is not None
        assert res2.matched_preference.preference_id == "gen-new"

    def test_no_duplicate_questions_within_batch_or_for_already_covered_and_dismissed(self):
        profile = PreferenceProfile(
            entries=[
                _entry(
                    "pref-collection",
                    PreferenceDimension.DATA_COLLECTION,
                    PreferenceLevel.STRICT,
                )
            ],
            dismissed_question_keys=["data_retention:general"],
        )

        practices = [
            # Already covered -> 0 questions
            PolicyPractice(
                practice_id="f1",
                title="Collects email address",
                dimension=PreferenceDimension.DATA_COLLECTION,
            ),
            # Two practices in unanswered TARGETED_ADVERTISING -> deduplicated to 1 question
            PolicyPractice(
                practice_id="f2",
                title="Uses ad pixels",
                dimension=PreferenceDimension.TARGETED_ADVERTISING,
            ),
            PolicyPractice(
                practice_id="f3",
                title="Runs retargeting campaigns",
                dimension=PreferenceDimension.TARGETED_ADVERTISING,
            ),
            # Dismissed general retention question -> still UNANSWERED (not consent), no re-ask
            PolicyPractice(
                practice_id="f4",
                title="Retains logs",
                dimension=PreferenceDimension.DATA_RETENTION,
            ),
        ]

        report = evaluate_policy_coverage(profile, practices)
        assert report.covered_count == 1
        assert report.unanswered_count == 3
        assert len(report.proposed_questions) == 1
        q = report.proposed_questions[0]
        assert q.dimension == PreferenceDimension.TARGETED_ADVERTISING
        assert q.related_practice_ids == ["f2", "f3"]

        # f4 remains uncovered (not treated as consent) even though question was suppressed
        f4_eval = report.evaluations[3]
        assert f4_eval.coverage_status == CoverageStatus.UNANSWERED
        assert f4_eval.is_covered is False
        assert f4_eval.needs_follow_up is False

    def test_insufficient_policy_info_and_unsupported_practices_do_not_generate_questions(self):
        profile = PreferenceProfile(entries=[])

        practices = [
            PolicyPractice(
                practice_id="u1",
                title="Children's privacy governance",
                dimension=None,
                raw_category=FindingCategory.CHILDRENS_PRIVACY,
            ),
            PolicyPractice(
                practice_id="u2",
                title="Unclear sharing practice",
                dimension=PreferenceDimension.THIRD_PARTY_SHARING,
                disclosure_status=DisclosureStatus.UNCERTAIN,
            ),
            PolicyPractice(
                practice_id="u3",
                title="Unverified claim",
                dimension=PreferenceDimension.DATA_COLLECTION,
                disclosure_status=DisclosureStatus.DISCLOSED,
                is_established=False,
            ),
        ]

        report = evaluate_policy_coverage(profile, practices)
        assert report.unresolved_count == 3
        assert report.proposed_questions == []
        assert report.evaluations[0].coverage_status == CoverageStatus.UNSUPPORTED_PRACTICE
        assert report.evaluations[1].coverage_status == CoverageStatus.INSUFFICIENT_POLICY_INFO
        assert report.evaluations[2].coverage_status == CoverageStatus.INSUFFICIENT_POLICY_INFO

    def test_practices_from_analysis_adapter_maps_m2_findings_cleanly(self):
        analysis = AnalysisResult(
            document_title="Sample Policy",
            summary="Collects email and uses TLS security.",
            findings=[
                PolicyFinding(
                    finding_id="find-0001",
                    category=FindingCategory.DATA_COLLECTION,
                    title="Email collection",
                    summary="Collects email at signup.",
                    disclosure_status=DisclosureStatus.DISCLOSED,
                    evidence=[
                        EvidenceReference(
                            quote="We collect your email.",
                            start_offset=0,
                            end_offset=22,
                        )
                    ],
                ),
                PolicyFinding(
                    finding_id="find-0002",
                    category=FindingCategory.SECURITY,
                    title="TLS encryption",
                    summary="Uses TLS encryption.",
                    disclosure_status=DisclosureStatus.DISCLOSED,
                    evidence=[
                        EvidenceReference(
                            quote="Data is encrypted via TLS.",
                            start_offset=24,
                            end_offset=50,
                        )
                    ],
                ),
            ],
        )

        practices = practices_from_analysis(analysis, policy_id="policy-1")
        assert len(practices) == 2
        assert practices[0].dimension == PreferenceDimension.DATA_COLLECTION
        assert practices[0].is_established is True
        assert practices[1].dimension is None

    def test_policy_scoped_contextual_preference_only_applies_to_matching_policy(self):
        profile = PreferenceProfile(
            entries=[
                _entry(
                    "pref-policy-a",
                    PreferenceDimension.DATA_COLLECTION,
                    PreferenceLevel.RELAXED,
                    source=PreferenceSource.POLICY_CLARIFICATION,
                    scope=PreferenceScope.CONTEXTUAL,
                    context=PracticeContext(
                        purpose=PracticePurpose.ANALYTICS,
                        policy_scope_id="policy-a",
                    ),
                )
            ]
        )
        practice_a = PolicyPractice(
            practice_id="f1",
            title="Analytics telemetry",
            dimension=PreferenceDimension.DATA_COLLECTION,
            policy_id="policy-a",
            context=PracticeContext(purpose=PracticePurpose.ANALYTICS),
        )
        practice_b = PolicyPractice(
            practice_id="f2",
            title="Analytics telemetry",
            dimension=PreferenceDimension.DATA_COLLECTION,
            policy_id="policy-b",
            context=PracticeContext(purpose=PracticePurpose.ANALYTICS),
        )

        res_a = evaluate_practice_coverage(profile, practice_a)
        res_b = evaluate_practice_coverage(profile, practice_b)
        assert res_a.coverage_status == CoverageStatus.COVERED_BY_CONTEXTUAL
        assert res_a.is_covered is True
        assert res_b.coverage_status == CoverageStatus.MATERIAL_NEW_VARIATION
        assert res_b.is_covered is False
        assert res_b.needs_follow_up is True

    def test_advertising_across_data_use_data_sharing_and_cookies_triggers_targeted_ad_coverage(self):
        ev = EvidenceReference(quote="Example quote.", start_offset=0, end_offset=14)
        ad_sharing_finding = PolicyFinding(
            finding_id="f-share-ad",
            category=FindingCategory.DATA_SHARING,
            title="Shares data with advertising partners",
            summary="Shares browsing data with ad partners.",
            disclosure_status=DisclosureStatus.DISCLOSED,
            context=PracticeContext(
                purpose=PracticePurpose.ADVERTISING,
                recipient=RecipientType.ADVERTISING_PARTNER,
                data_category=DataCategory.USAGE_BROWSING,
            ),
            evidence=[ev],
        )
        ad_data_use_finding = PolicyFinding(
            finding_id="f-use-ad",
            category=FindingCategory.DATA_USE,
            title="Uses activity for behavioural advertising",
            summary="Builds ad profiles.",
            disclosure_status=DisclosureStatus.DISCLOSED,
            context=PracticeContext(
                purpose=PracticePurpose.BEHAVIOURAL_ADVERTISING,
                data_category=DataCategory.USAGE_BROWSING,
            ),
            evidence=[ev],
        )
        ad_cookie_finding = PolicyFinding(
            finding_id="f-cookie-ad",
            category=FindingCategory.COOKIES_TRACKING,
            title="Advertising cookies",
            summary="Uses third-party ad cookies.",
            disclosure_status=DisclosureStatus.DISCLOSED,
            context=PracticeContext(
                purpose=PracticePurpose.ADVERTISING,
                recipient=RecipientType.ADVERTISING_PARTNERS,
            ),
            evidence=[ev],
        )
        uncontextualized_use = PolicyFinding(
            finding_id="f-use-plain",
            category=FindingCategory.DATA_USE,
            title="Uses data for product operations",
            summary="Internal use without ad context.",
            disclosure_status=DisclosureStatus.DISCLOSED,
            context=None,
            evidence=[ev],
        )

        # 1. Missing context is never invented as advertising
        assert (
            finding_to_policy_practice(uncontextualized_use).dimension
            == PreferenceDimension.SECONDARY_USE_PROFILING
        )
        assert (
            finding_to_policy_practice(ad_data_use_finding).dimension
            == PreferenceDimension.TARGETED_ADVERTISING
        )
        assert (
            finding_to_policy_practice(ad_cookie_finding).dimension
            == PreferenceDimension.TARGETED_ADVERTISING
        )

        # 2. Unanswered profile -> all 3 ad findings map/route cleanly to 1 deduplicated TARGETED_ADVERTISING question
        practices = [
            finding_to_policy_practice(ad_sharing_finding),
            finding_to_policy_practice(ad_data_use_finding),
            finding_to_policy_practice(ad_cookie_finding),
        ]
        report_empty = evaluate_policy_coverage(PreferenceProfile(), practices)
        assert len(report_empty.proposed_questions) == 1
        assert report_empty.proposed_questions[0].dimension == PreferenceDimension.TARGETED_ADVERTISING
        assert report_empty.proposed_questions[0].related_practice_ids == [
            "f-share-ad",
            "f-use-ad",
            "f-cookie-ad",
        ]

        # 3. General balanced preference on THIRD_PARTY_SHARING does NOT silently suppress ad sharing escalation
        balanced_sharing = PreferenceProfile(
            entries=[
                _entry("p-share", PreferenceDimension.THIRD_PARTY_SHARING, PreferenceLevel.BALANCED)
            ]
        )
        res_escalated = evaluate_practice_coverage(
            balanced_sharing, finding_to_policy_practice(ad_sharing_finding)
        )
        assert res_escalated.coverage_status == CoverageStatus.MATERIAL_NEW_VARIATION
        assert res_escalated.needs_follow_up is True

        # 4. Explicit contextual preference prevents redundant questions
        contextual_ad_sharing = PreferenceProfile(
            entries=[
                _entry(
                    "p-ctx-ad",
                    PreferenceDimension.THIRD_PARTY_SHARING,
                    PreferenceLevel.STRICT,
                    source=PreferenceSource.POLICY_CLARIFICATION,
                    scope=PreferenceScope.CONTEXTUAL,
                    context=PracticeContext(
                        purpose=PracticePurpose.ADVERTISING,
                        recipient=RecipientType.ADVERTISING_PARTNER,
                    ),
                )
            ]
        )
        res_ctx = evaluate_practice_coverage(
            contextual_ad_sharing, finding_to_policy_practice(ad_sharing_finding)
        )
        assert res_ctx.coverage_status == CoverageStatus.COVERED_BY_CONTEXTUAL
        assert res_ctx.needs_follow_up is False
