"""Deterministic Personal Privacy Fit Score engine (preference-dependent, M3.2).

Compares verified policy findings (and flagged omissions) against a user's
``PreferenceProfile`` by reusing M3.1's deterministic ``evaluate_policy_coverage()``
rules rather than duplicating matching or contextual precedence logic.

Key guarantees:
  - Unanswered, ``unsure``, and ``suggested_inferred`` preferences are excluded
    from the score denominator and numerator (never treated as consent).
  - Returns ``score=None`` with ``ScoreStatus.UNANSWERED`` when the user has no
    authoritative answered preferences.
  - Returns ``score=None`` with ``ScoreStatus.INSUFFICIENT_EVIDENCE`` when
    extraction quality failed or zero verified findings exist.
  - Safety Score and Fit Score remain strictly separate.
"""

from __future__ import annotations

from statistics import mean

from app.schemas.analysis import (
    AnalysisResult,
    DisclosureStatus,
    EvidenceReference,
    FindingCategory,
    MissingInformationDisclosure,
    PolicyFinding,
    PracticeStance,
)
from app.schemas.preferences import (
    CoverageStatus,
    PolicyCoverageReport,
    PracticeCoverageResult,
    PreferenceDimension,
    PreferenceLevel,
    PreferenceProfile,
)
from app.schemas.scoring import (
    AlignmentResult,
    PersonalPrivacyFitScore,
    PolicyScoringResult,
    PrivacySafetyScore,
    ScoreFactor,
    ScoreStatus,
)
from app.services.preferences.coverage import (
    CATEGORY_TO_PREFERENCE_DIMENSION,
    evaluate_policy_coverage,
    practices_from_analysis,
)
from app.services.scoring.safety import calculate_privacy_safety_score

FIT_DIMENSION_WEIGHTS: dict[PreferenceDimension, float] = {
    PreferenceDimension.DATA_COLLECTION: 14.0,
    PreferenceDimension.LOCATION_DEVICE_TRACKING: 14.0,
    PreferenceDimension.TARGETED_ADVERTISING: 16.0,
    PreferenceDimension.THIRD_PARTY_SHARING: 16.0,
    PreferenceDimension.DATA_RETENTION: 12.0,
    PreferenceDimension.USER_RIGHTS: 12.0,
    PreferenceDimension.SECONDARY_USE_PROFILING: 10.0,
    PreferenceDimension.INTERNATIONAL_TRANSFERS: 6.0,
}

_FIT_DIMENSION_LABELS: dict[PreferenceDimension, str] = {
    PreferenceDimension.DATA_COLLECTION: "Data Collection Minimisation",
    PreferenceDimension.LOCATION_DEVICE_TRACKING: "Location & Device Tracking",
    PreferenceDimension.TARGETED_ADVERTISING: "Targeted Advertising",
    PreferenceDimension.THIRD_PARTY_SHARING: "Third-Party Sharing",
    PreferenceDimension.DATA_RETENTION: "Data Retention & Deletion",
    PreferenceDimension.USER_RIGHTS: "User Rights & Control",
    PreferenceDimension.SECONDARY_USE_PROFILING: "Secondary Use & Profiling",
    PreferenceDimension.INTERNATIONAL_TRANSFERS: "International Transfers",
}

_ALIGNMENT_SEVERITY_ORDER: dict[AlignmentResult, int] = {
    AlignmentResult.CONFLICT: 0,
    AlignmentResult.PARTIAL_OR_UNCLEAR: 1,
    AlignmentResult.ALIGNED: 2,
    AlignmentResult.SKIPPED: 3,
}


def _evaluate_finding_alignment(
    finding: PolicyFinding,
    coverage: PracticeCoverageResult,
) -> tuple[AlignmentResult, float, str]:
    """Map one (verified finding, M3.1 coverage result) pair to alignment and ratio."""
    stance = finding.practice_stance
    disclosure = finding.disclosure_status

    # Materially new variation: user's answered preference did not authorize this purpose/context.
    if coverage.coverage_status == CoverageStatus.MATERIAL_NEW_VARIATION:
        if stance == PracticeStance.INTRUSIVE_OR_BROAD:
            return (
                AlignmentResult.CONFLICT,
                0.0,
                f"Materially different practice ({finding.title}) conflicts with your narrower preference.",
            )
        return (
            AlignmentResult.PARTIAL_OR_UNCLEAR,
            0.35,
            f"Materially different context ({finding.title}) requires your clarification.",
        )

    matched = coverage.matched_preference
    assert matched is not None and matched.level is not None
    level = matched.level

    if level == PreferenceLevel.STRICT:
        if stance == PracticeStance.PROTECTIVE and disclosure == DisclosureStatus.DISCLOSED:
            return AlignmentResult.ALIGNED, 1.0, "Protective practice aligns with your strict preference."
        if stance == PracticeStance.PROTECTIVE:
            return (
                AlignmentResult.PARTIAL_OR_UNCLEAR,
                0.60,
                "Protective intent is present, but policy wording is vague or uncertain.",
            )
        if stance == PracticeStance.NECESSARY_OR_STANDARD:
            return (
                AlignmentResult.PARTIAL_OR_UNCLEAR,
                0.50,
                "Essential/standard practice goes slightly beyond strict minimisation.",
            )
        if stance == PracticeStance.UNCLEAR or disclosure in (
            DisclosureStatus.VAGUE_OR_AMBIGUOUS,
            DisclosureStatus.UNCERTAIN,
        ):
            return (
                AlignmentResult.PARTIAL_OR_UNCLEAR,
                0.35,
                "Policy wording is too vague or unclear to confirm alignment with your strict preference.",
            )
        return (
            AlignmentResult.CONFLICT,
            0.0,
            "Intrusive or broad practice conflicts with your strict preference.",
        )

    if level == PreferenceLevel.BALANCED:
        if stance == PracticeStance.PROTECTIVE:
            return AlignmentResult.ALIGNED, 1.0, "Protective practice meets your balanced preference."
        if stance == PracticeStance.NECESSARY_OR_STANDARD:
            if disclosure == DisclosureStatus.DISCLOSED:
                return (
                    AlignmentResult.ALIGNED,
                    1.0,
                    "Disclosed essential/standard practice aligns with your balanced preference.",
                )
            return (
                AlignmentResult.PARTIAL_OR_UNCLEAR,
                0.50,
                "Operational practice is disclosed vaguely without clear bounds.",
            )
        if stance == PracticeStance.UNCLEAR:
            return (
                AlignmentResult.PARTIAL_OR_UNCLEAR,
                0.40,
                "Unclear practice scope prevents confirming alignment.",
            )
        return (
            AlignmentResult.CONFLICT,
            0.0,
            "Intrusive or broad practice conflicts with your balanced preference.",
        )

    # level == PreferenceLevel.RELAXED
    if stance in (PracticeStance.PROTECTIVE, PracticeStance.NECESSARY_OR_STANDARD):
        return (
            AlignmentResult.ALIGNED,
            1.0,
            "Disclosed practice aligns with your flexible preference (independent of overall safety rating).",
        )
    if stance == PracticeStance.INTRUSIVE_OR_BROAD:
        return (
            AlignmentResult.ALIGNED,
            1.0,
            "Matches your explicit flexible preference for this dimension, even though the practice carries privacy risk.",
        )
    return (
        AlignmentResult.PARTIAL_OR_UNCLEAR,
        0.50,
        "Policy wording is unclear even under a flexible preference.",
    )


def _deduplicate_evidence(findings: list[PolicyFinding]) -> list[EvidenceReference]:
    seen: set[tuple[str, int, int]] = set()
    refs: list[EvidenceReference] = []
    for f in findings:
        for ev in f.evidence:
            key = (ev.quote, ev.start_offset, ev.end_offset)
            if key not in seen:
                seen.add(key)
                refs.append(ev)
    return refs


def _dominant_disclosure_status(findings: list[PolicyFinding]) -> DisclosureStatus:
    priority = {
        DisclosureStatus.UNCERTAIN: 0,
        DisclosureStatus.VAGUE_OR_AMBIGUOUS: 1,
        DisclosureStatus.NOT_MENTIONED: 2,
        DisclosureStatus.DISCLOSED: 3,
    }
    return min((f.disclosure_status for f in findings), key=lambda s: priority[s])


def _dominant_stance(findings: list[PolicyFinding]) -> PracticeStance:
    order = {
        PracticeStance.INTRUSIVE_OR_BROAD: 0,
        PracticeStance.UNCLEAR: 1,
        PracticeStance.NECESSARY_OR_STANDARD: 2,
        PracticeStance.PROTECTIVE: 3,
    }
    return min((f.practice_stance for f in findings), key=lambda s: order[s])


def calculate_personal_fit_score(
    analysis: AnalysisResult,
    profile: PreferenceProfile,
    *,
    coverage_report: PolicyCoverageReport | None = None,
    extraction_quality_ok: bool = True,
) -> PersonalPrivacyFitScore:
    """Compute a deterministic Personal Privacy Fit Score reusing M3.1 coverage rules."""
    verified_findings = [f for f in analysis.findings if f.evidence]
    findings_by_id: dict[str, PolicyFinding] = {f.finding_id: f for f in verified_findings}

    if not extraction_quality_ok or not verified_findings:
        return PersonalPrivacyFitScore(
            score=None,
            status=ScoreStatus.INSUFFICIENT_EVIDENCE,
            explanation=(
                "Personal Privacy Fit Score unavailable because there are not enough "
                "verified findings from a valid extraction."
            ),
            profile_id=profile.profile_id,
            skipped_dimensions=[d.value for d in PreferenceDimension],
            coverage_report=coverage_report,
        )

    practices = practices_from_analysis(analysis)
    report = coverage_report or evaluate_policy_coverage(profile, practices)

    authoritative_dims = {e.dimension for e in profile.entries if e.is_authoritative}
    if not authoritative_dims:
        return PersonalPrivacyFitScore(
            score=None,
            status=ScoreStatus.UNANSWERED,
            explanation=(
                "Answer at least one privacy preference to calculate your Personal "
                "Privacy Fit Score. Unanswered or unsure preferences are never treated as consent."
            ),
            profile_id=profile.profile_id,
            skipped_dimensions=[d.value for d in PreferenceDimension],
            factors=[
                ScoreFactor(
                    dimension=d.value,
                    label=_FIT_DIMENSION_LABELS[d],
                    alignment=AlignmentResult.SKIPPED,
                    points_awarded=0.0,
                    max_points=0.0,
                    explanation="Skipped because this preference is unanswered, unsure, or unconfirmed.",
                )
                for d in PreferenceDimension
            ],
            coverage_report=report,
        )

    # Index M3.1 coverage evaluations per PreferenceDimension for verified findings only.
    dim_pairs: dict[PreferenceDimension, list[tuple[PolicyFinding, PracticeCoverageResult]]] = {
        d: [] for d in PreferenceDimension
    }
    for ev in report.evaluations:
        if ev.dimension is None or ev.practice_id not in findings_by_id:
            continue
        finding = findings_by_id[ev.practice_id]
        dim_pairs[ev.dimension].append((finding, ev))

    missing_by_dim: dict[PreferenceDimension, list[MissingInformationDisclosure]] = {
        d: [] for d in PreferenceDimension
    }
    for md in analysis.missing_disclosures:
        mapped = CATEGORY_TO_PREFERENCE_DIMENSION.get(md.category)
        if mapped is not None:
            missing_by_dim[mapped].append(md)

    evaluated_dimensions: list[str] = []
    skipped_dimensions: list[str] = []
    factors: list[ScoreFactor] = []
    total_awarded = 0.0
    total_max = 0.0

    for dim in PreferenceDimension:
        label = _FIT_DIMENSION_LABELS[dim]
        weight = FIT_DIMENSION_WEIGHTS[dim]

        if dim not in authoritative_dims:
            skipped_dimensions.append(dim.value)
            factors.append(
                ScoreFactor(
                    dimension=dim.value,
                    label=label,
                    alignment=AlignmentResult.SKIPPED,
                    points_awarded=0.0,
                    max_points=0.0,
                    explanation="Excluded from scoring because this preference is unanswered, unsure, or unconfirmed.",
                )
            )
            continue

        pairs = dim_pairs[dim]
        dim_missing = missing_by_dim[dim]

        # Filter to actionable evaluated items (skip INSUFFICIENT_POLICY_INFO items when other practices exist,
        # or handle gracefully).
        scorable_pairs = [
            (f, cov)
            for (f, cov) in pairs
            if cov.coverage_status
            in (
                CoverageStatus.COVERED_BY_CONTEXTUAL,
                CoverageStatus.COVERED_BY_GENERAL,
                CoverageStatus.MATERIAL_NEW_VARIATION,
            )
        ]

        if scorable_pairs:
            outcomes = [_evaluate_finding_alignment(f, cov) for (f, cov) in scorable_pairs]
            ratios = [o[1] for o in outcomes]
            worst_alignment = min((o[0] for o in outcomes), key=lambda a: _ALIGNMENT_SEVERITY_ORDER[a])
            agg_ratio = 0.70 * min(ratios) + 0.30 * mean(ratios)
            awarded = round(weight * agg_ratio, 2)
            dim_findings = [f for (f, _) in scorable_pairs]

            evaluated_dimensions.append(dim.value)
            total_awarded += awarded
            total_max += weight

            # Surface the highest-severity explanation clearly.
            primary_reason = next(o[2] for o in outcomes if o[0] == worst_alignment)
            factors.append(
                ScoreFactor(
                    dimension=dim.value,
                    label=label,
                    category=dim_findings[0].category,
                    practice_stance=_dominant_stance(dim_findings),
                    disclosure_status=_dominant_disclosure_status(dim_findings),
                    alignment=worst_alignment,
                    points_awarded=awarded,
                    max_points=weight,
                    explanation=primary_reason,
                    finding_ids=[f.finding_id for f in dim_findings],
                    evidence=_deduplicate_evidence(dim_findings),
                )
            )
        elif dim_missing:
            awarded = round(weight * 0.35, 2)
            topics = ", ".join(m.topic for m in dim_missing[:2])
            evaluated_dimensions.append(dim.value)
            total_awarded += awarded
            total_max += weight
            factors.append(
                ScoreFactor(
                    dimension=dim.value,
                    label=label,
                    category=dim_missing[0].category,
                    practice_stance=None,
                    disclosure_status=dim_missing[0].status,
                    alignment=AlignmentResult.PARTIAL_OR_UNCLEAR,
                    points_awarded=awarded,
                    max_points=weight,
                    explanation=(
                        f"You expressed a preference for {label}, but the policy omits "
                        f"disclosure ({topics})."
                    ),
                    finding_ids=[],
                    evidence=[],
                )
            )
        else:
            skipped_dimensions.append(dim.value)
            factors.append(
                ScoreFactor(
                    dimension=dim.value,
                    label=label,
                    alignment=AlignmentResult.SKIPPED,
                    points_awarded=0.0,
                    max_points=0.0,
                    explanation="No disclosed practices or flagged omissions in this policy matched this preference.",
                )
            )

    if total_max <= 0 or not evaluated_dimensions:
        return PersonalPrivacyFitScore(
            score=None,
            status=ScoreStatus.INSUFFICIENT_EVIDENCE,
            explanation=(
                "Personal Privacy Fit Score unavailable because none of your answered "
                "preferences were addressed by verified findings in this policy."
            ),
            profile_id=profile.profile_id,
            evaluated_dimensions=[],
            skipped_dimensions=skipped_dimensions,
            factors=factors,
            coverage_report=report,
        )

    final_score = max(0, min(100, round(100.0 * total_awarded / total_max)))
    return PersonalPrivacyFitScore(
        score=final_score,
        status=ScoreStatus.COMPUTED,
        explanation=(
            f"Computed across {len(evaluated_dimensions)} answered preference dimension(s) "
            f"(separate from the Privacy Safety Score; {len(skipped_dimensions)} dimension(s) excluded)."
        ),
        profile_id=profile.profile_id,
        evaluated_dimensions=evaluated_dimensions,
        skipped_dimensions=skipped_dimensions,
        factors=factors,
        coverage_report=report,
    )


def score_policy_analysis(
    analysis: AnalysisResult,
    profile: PreferenceProfile | None = None,
    *,
    extraction_quality_ok: bool = True,
) -> PolicyScoringResult:
    """Compute independent Privacy Safety Score and optional Personal Fit Score."""
    safety: PrivacySafetyScore = calculate_privacy_safety_score(
        analysis,
        extraction_quality_ok=extraction_quality_ok,
    )
    fit: PersonalPrivacyFitScore | None = (
        calculate_personal_fit_score(
            analysis,
            profile,
            extraction_quality_ok=extraction_quality_ok,
        )
        if profile is not None
        else None
    )
    return PolicyScoringResult(safety_score=safety, fit_score=fit)
