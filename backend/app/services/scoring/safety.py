"""Deterministic Privacy Safety Score engine (preference-independent, M3.2).

Evaluates a verified ``AnalysisResult`` strictly independently of any user
``PreferenceProfile``.  Unverified findings (empty ``evidence``) are ignored,
and insufficient-evidence or poor-extraction policies produce ``score=None``
rather than fabricating a misleading number.

Documented Formula
------------------
Weights across 8 safety dimensions sum to 100.0:
  - third_party_sharing      : 18.0
  - tracking_and_advertising : 16.0
  - data_collection          : 14.0
  - data_retention           : 14.0
  - user_rights              : 14.0
  - security                 : 10.0
  - secondary_use_profiling  :  8.0
  - international_transfers  :  6.0

Each verified finding yields a base ratio in [0.05, 1.00] from its
``practice_stance`` adjusted for ``disclosure_status``:
  - protective            : 1.00 (capped at 0.65 if vague, 0.50 if uncertain)
  - necessary_or_standard : 0.72
  - unclear               : 0.40
  - intrusive_or_broad    : 0.15 (transparency does NOT flip intrusive to positive)
  - clarity penalties     : vague_or_ambiguous -0.20, uncertain -0.30

When a dimension has multiple verified findings, ratios combine conservatively:
  dimension_ratio = 0.65 * min(ratios) + 0.35 * mean(ratios)

When a dimension has no verified findings but is flagged in
``missing_disclosures``, a transparency uncertainty factor (0.35 * weight) is
applied (without assuming an unmentioned intrusive practice occurs).

The overall score normalizes ``sum(points_awarded) / sum(evaluated_max_points)``
on [0, 100] and skips dimensions not addressed by the policy.
"""

from __future__ import annotations

from statistics import mean

from app.schemas.analysis import (
    AnalysisResult,
    DataCategory,
    DisclosureStatus,
    EvidenceReference,
    FindingCategory,
    MissingInformationDisclosure,
    PolicyFinding,
    PracticePurpose,
    PracticeStance,
    RecipientType,
)
from app.schemas.scoring import PrivacySafetyScore, ScoreFactor, ScoreStatus

SAFETY_DIMENSION_WEIGHTS: dict[str, float] = {
    "third_party_sharing": 18.0,
    "tracking_and_advertising": 16.0,
    "data_collection": 14.0,
    "data_retention": 14.0,
    "user_rights": 14.0,
    "security": 10.0,
    "secondary_use_profiling": 8.0,
    "international_transfers": 6.0,
}

_SAFETY_DIMENSION_LABELS: dict[str, str] = {
    "third_party_sharing": "Third-Party Sharing",
    "tracking_and_advertising": "Tracking & Advertising",
    "data_collection": "Data Collection",
    "data_retention": "Data Retention & Deletion",
    "user_rights": "User Rights & Control",
    "security": "Security Safeguards",
    "secondary_use_profiling": "Secondary Use & Profiling",
    "international_transfers": "International Transfers",
}

_STANCE_BASE_RATIO: dict[PracticeStance, float] = {
    PracticeStance.PROTECTIVE: 1.00,
    PracticeStance.NECESSARY_OR_STANDARD: 0.72,
    PracticeStance.UNCLEAR: 0.40,
    PracticeStance.INTRUSIVE_OR_BROAD: 0.15,
}

_STANCE_SEVERITY_ORDER: dict[PracticeStance, int] = {
    PracticeStance.INTRUSIVE_OR_BROAD: 0,
    PracticeStance.UNCLEAR: 1,
    PracticeStance.NECESSARY_OR_STANDARD: 2,
    PracticeStance.PROTECTIVE: 3,
}

_MISSING_DISCLOSURE_RATIO = 0.35

_OPERATIONAL_NON_AD_PURPOSES: frozenset[PracticePurpose] = frozenset(
    {
        PracticePurpose.ESSENTIAL_SERVICE,
        PracticePurpose.SERVICE_DELIVERY,
        PracticePurpose.ORDER_FULFILMENT,
        PracticePurpose.SECURITY_FRAUD,
        PracticePurpose.ANALYTICS,
    }
)
_AD_PURPOSES: frozenset[PracticePurpose] = frozenset(
    {
        PracticePurpose.ADVERTISING,
        PracticePurpose.BEHAVIOURAL_ADVERTISING,
        PracticePurpose.DATA_BROKERAGE,
    }
)
_AD_RECIPIENTS: frozenset[RecipientType] = frozenset(
    {
        RecipientType.ADVERTISING_PARTNERS,
        RecipientType.ADVERTISING_PARTNER,
        RecipientType.DATA_BROKERS,
    }
)

_CATEGORY_TO_SAFETY_DIMENSION: dict[FindingCategory, str] = {
    FindingCategory.DATA_SHARING: "third_party_sharing",
    FindingCategory.COOKIES_TRACKING: "tracking_and_advertising",
    FindingCategory.DATA_COLLECTION: "data_collection",
    FindingCategory.DATA_RETENTION: "data_retention",
    FindingCategory.USER_RIGHTS: "user_rights",
    FindingCategory.SECURITY: "security",
    FindingCategory.DATA_USE: "secondary_use_profiling",
    FindingCategory.INTERNATIONAL_TRANSFERS: "international_transfers",
}


def _resolve_safety_dimension_for_finding(finding: PolicyFinding) -> str | None:
    ctx = finding.context
    cat = finding.category

    if ctx is not None:
        if (
            ctx.data_category == DataCategory.LOCATION_DEVICE
            and cat in (FindingCategory.DATA_COLLECTION, FindingCategory.COOKIES_TRACKING)
        ):
            return "tracking_and_advertising"

        if cat == FindingCategory.COOKIES_TRACKING:
            if ctx.purpose in _AD_PURPOSES or ctx.recipient in _AD_RECIPIENTS:
                return "tracking_and_advertising"
            if ctx.purpose in _OPERATIONAL_NON_AD_PURPOSES:
                return "data_collection"

    return _CATEGORY_TO_SAFETY_DIMENSION.get(cat)


def _score_single_finding(finding: PolicyFinding) -> float:
    base = _STANCE_BASE_RATIO[finding.practice_stance]
    status = finding.disclosure_status

    if status == DisclosureStatus.DISCLOSED:
        ratio = base
    elif status == DisclosureStatus.VAGUE_OR_AMBIGUOUS:
        ratio = max(0.05, base - 0.20)
        if finding.practice_stance == PracticeStance.PROTECTIVE:
            ratio = min(ratio, 0.65)
    elif status == DisclosureStatus.UNCERTAIN:
        ratio = max(0.05, base - 0.30)
        ratio = min(ratio, 0.50)
    else:  # NOT_MENTIONED
        ratio = 0.30

    return round(ratio, 4)


def _dominant_disclosure_status(findings: list[PolicyFinding]) -> DisclosureStatus:
    priority = {
        DisclosureStatus.UNCERTAIN: 0,
        DisclosureStatus.VAGUE_OR_AMBIGUOUS: 1,
        DisclosureStatus.NOT_MENTIONED: 2,
        DisclosureStatus.DISCLOSED: 3,
    }
    return min((f.disclosure_status for f in findings), key=lambda s: priority[s])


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


def _build_finding_explanation(
    label: str,
    findings: list[PolicyFinding],
    worst_stance: PracticeStance,
    dom_status: DisclosureStatus,
) -> str:
    stance_desc = {
        PracticeStance.PROTECTIVE: "protective privacy practices",
        PracticeStance.NECESSARY_OR_STANDARD: "standard operational practices",
        PracticeStance.INTRUSIVE_OR_BROAD: "intrusive or broad practices",
        PracticeStance.UNCLEAR: "unclear practice scope",
    }[worst_stance]

    clarity_note = ""
    if dom_status == DisclosureStatus.VAGUE_OR_AMBIGUOUS:
        clarity_note = " with vague or ambiguous wording"
    elif dom_status == DisclosureStatus.UNCERTAIN:
        clarity_note = " with conflicting or uncertain disclosure"

    titles = ", ".join(f.title for f in findings[:2])
    if len(findings) > 2:
        titles += f" (+{len(findings) - 2} more)"
    return f"{label}: verified evidence shows {stance_desc}{clarity_note} ({titles})."


def calculate_privacy_safety_score(
    analysis: AnalysisResult,
    *,
    extraction_quality_ok: bool = True,
) -> PrivacySafetyScore:
    """Compute a deterministic, preference-independent Privacy Safety Score."""
    verified_findings = [f for f in analysis.findings if f.evidence]

    if not extraction_quality_ok:
        return PrivacySafetyScore(
            score=None,
            status=ScoreStatus.INSUFFICIENT_EVIDENCE,
            explanation=(
                "Privacy Safety Score unavailable because document extraction reported "
                "quality errors."
            ),
            skipped_dimensions=list(SAFETY_DIMENSION_WEIGHTS.keys()),
        )

    if not verified_findings:
        return PrivacySafetyScore(
            score=None,
            status=ScoreStatus.INSUFFICIENT_EVIDENCE,
            explanation=(
                "Privacy Safety Score unavailable because no verified policy findings "
                "with supporting quotations were established."
            ),
            skipped_dimensions=list(SAFETY_DIMENSION_WEIGHTS.keys()),
        )

    has_substantive_finding = any(
        not (
            f.practice_stance == PracticeStance.UNCLEAR
            and f.disclosure_status in (DisclosureStatus.UNCERTAIN, DisclosureStatus.NOT_MENTIONED)
        )
        for f in verified_findings
    )
    if not has_substantive_finding:
        return PrivacySafetyScore(
            score=None,
            status=ScoreStatus.INSUFFICIENT_EVIDENCE,
            explanation=(
                "Privacy Safety Score unavailable because all verified findings remain "
                "unclear without sufficient practice detail."
            ),
            skipped_dimensions=list(SAFETY_DIMENSION_WEIGHTS.keys()),
        )

    findings_by_dim: dict[str, list[PolicyFinding]] = {dim: [] for dim in SAFETY_DIMENSION_WEIGHTS}
    for f in verified_findings:
        dim = _resolve_safety_dimension_for_finding(f)
        if dim is not None:
            findings_by_dim[dim].append(f)

    missing_by_dim: dict[str, list[MissingInformationDisclosure]] = {
        dim: [] for dim in SAFETY_DIMENSION_WEIGHTS
    }
    for md in analysis.missing_disclosures:
        dim = _CATEGORY_TO_SAFETY_DIMENSION.get(md.category)
        if dim is not None:
            missing_by_dim[dim].append(md)

    evaluated_dimensions: list[str] = []
    skipped_dimensions: list[str] = []
    factors: list[ScoreFactor] = []
    total_awarded = 0.0
    total_max = 0.0

    for dim, weight in SAFETY_DIMENSION_WEIGHTS.items():
        label = _SAFETY_DIMENSION_LABELS[dim]
        dim_findings = findings_by_dim[dim]
        dim_missing = missing_by_dim[dim]

        if dim_findings:
            ratios = [_score_single_finding(f) for f in dim_findings]
            agg_ratio = 0.65 * min(ratios) + 0.35 * mean(ratios)
            awarded = round(weight * agg_ratio, 2)
            worst_stance = min(
                (f.practice_stance for f in dim_findings),
                key=lambda s: _STANCE_SEVERITY_ORDER[s],
            )
            dom_status = _dominant_disclosure_status(dim_findings)

            evaluated_dimensions.append(dim)
            total_awarded += awarded
            total_max += weight
            factors.append(
                ScoreFactor(
                    dimension=dim,
                    label=label,
                    category=dim_findings[0].category,
                    practice_stance=worst_stance,
                    disclosure_status=dom_status,
                    alignment=None,
                    points_awarded=awarded,
                    max_points=weight,
                    explanation=_build_finding_explanation(
                        label, dim_findings, worst_stance, dom_status
                    ),
                    finding_ids=[f.finding_id for f in dim_findings],
                    evidence=_deduplicate_evidence(dim_findings),
                )
            )
        elif dim_missing:
            awarded = round(weight * _MISSING_DISCLOSURE_RATIO, 2)
            topics = ", ".join(m.topic for m in dim_missing[:2])
            evaluated_dimensions.append(dim)
            total_awarded += awarded
            total_max += weight
            factors.append(
                ScoreFactor(
                    dimension=dim,
                    label=label,
                    category=dim_missing[0].category,
                    practice_stance=None,
                    disclosure_status=dim_missing[0].status,
                    alignment=None,
                    points_awarded=awarded,
                    max_points=weight,
                    explanation=(
                        f"{label}: policy omits disclosure ({topics}). Absence of "
                        "disclosure reduces transparency without proving an intrusive practice."
                    ),
                    finding_ids=[],
                    evidence=[],
                )
            )
        else:
            skipped_dimensions.append(dim)

    if total_max <= 0 or not evaluated_dimensions:
        return PrivacySafetyScore(
            score=None,
            status=ScoreStatus.INSUFFICIENT_EVIDENCE,
            explanation=(
                "Privacy Safety Score unavailable because no scorable privacy "
                "dimensions were established."
            ),
            skipped_dimensions=list(SAFETY_DIMENSION_WEIGHTS.keys()),
        )

    final_score = max(0, min(100, round(100.0 * total_awarded / total_max)))
    return PrivacySafetyScore(
        score=final_score,
        status=ScoreStatus.COMPUTED,
        explanation=(
            f"Computed independently of personal preferences across {len(evaluated_dimensions)} "
            f"safety dimension(s) from {len(verified_findings)} verified finding(s)."
        ),
        evaluated_dimensions=evaluated_dimensions,
        skipped_dimensions=skipped_dimensions,
        factors=factors,
    )
