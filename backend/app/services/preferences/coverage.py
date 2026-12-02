"""Deterministic privacy preference coverage and question-reuse engine (M3.1).

Evaluates whether disclosed policy practices are already covered by an existing
``PreferenceProfile``, reuses matching preferences (contextual before general),
and proposes targeted follow-up questions only when preferences are missing,
marked unsure, or when a policy introduces a materially new variation.

No LLM calls are made; all decisions rely on explicit enum mappings, context
specificity, and deterministic rules.
"""

from __future__ import annotations

from datetime import datetime

from app.schemas.analysis import AnalysisResult, DisclosureStatus, FindingCategory, PolicyFinding
from app.schemas.preferences import (
    CoverageStatus,
    DataCategory,
    FollowUpQuestion,
    PolicyCoverageReport,
    PolicyPractice,
    PracticeContext,
    PracticeCoverageResult,
    PracticePurpose,
    PreferenceDimension,
    PreferenceEntry,
    PreferenceLevel,
    PreferenceProfile,
    PreferenceScope,
    PreferenceSource,
    RecipientType,
)

# ── Explicit M2 FindingCategory → PreferenceDimension mapping ─────────────────
# Categories that relate primarily to security safeguards or legal governance
# (security, childrens_privacy, policy_changes, contact_governance) are not
# mapped to user preference choices and remain unsupported for preference reuse.

CATEGORY_TO_PREFERENCE_DIMENSION: dict[FindingCategory, PreferenceDimension] = {
    FindingCategory.DATA_COLLECTION: PreferenceDimension.DATA_COLLECTION,
    FindingCategory.COOKIES_TRACKING: PreferenceDimension.TARGETED_ADVERTISING,
    FindingCategory.DATA_SHARING: PreferenceDimension.THIRD_PARTY_SHARING,
    FindingCategory.DATA_RETENTION: PreferenceDimension.DATA_RETENTION,
    FindingCategory.USER_RIGHTS: PreferenceDimension.USER_RIGHTS,
    FindingCategory.DATA_USE: PreferenceDimension.SECONDARY_USE_PROFILING,
    FindingCategory.INTERNATIONAL_TRANSFERS: PreferenceDimension.INTERNATIONAL_TRANSFERS,
}

# Purposes and recipients considered core/operational for balanced acceptance.
_ESSENTIAL_PURPOSES: frozenset[PracticePurpose] = frozenset(
    {
        PracticePurpose.ESSENTIAL_SERVICE,
        PracticePurpose.SERVICE_DELIVERY,
        PracticePurpose.ORDER_FULFILMENT,
        PracticePurpose.SECURITY_FRAUD,
        PracticePurpose.USER_CONTROL,
    }
)

_ESSENTIAL_RECIPIENTS: frozenset[RecipientType] = frozenset(
    {
        RecipientType.NONE,
        RecipientType.ESSENTIAL_PROCESSORS,
        RecipientType.PAYMENT_PROCESSOR,
        RecipientType.DELIVERY_PROVIDER,
    }
)

# Purposes / recipients representing secondary or high-impact escalations when
# a user only gave a broad "balanced" preference or a narrow operational exception.
_ESCALATED_PURPOSES: frozenset[PracticePurpose] = frozenset(
    {
        PracticePurpose.ADVERTISING,
        PracticePurpose.BEHAVIOURAL_ADVERTISING,
        PracticePurpose.DATA_BROKERAGE,
        PracticePurpose.AI_TRAINING,
        PracticePurpose.MODEL_TRAINING,
    }
)

_ESCALATED_RECIPIENTS: frozenset[RecipientType] = frozenset(
    {
        RecipientType.ADVERTISING_PARTNERS,
        RecipientType.ADVERTISING_PARTNER,
        RecipientType.DATA_BROKERS,
        RecipientType.AI_PROVIDER,
    }
)

_DIMENSION_LABELS: dict[PreferenceDimension, str] = {
    PreferenceDimension.DATA_COLLECTION: "personal data collection",
    PreferenceDimension.LOCATION_DEVICE_TRACKING: "location and device tracking",
    PreferenceDimension.TARGETED_ADVERTISING: "targeted advertising and tracking",
    PreferenceDimension.THIRD_PARTY_SHARING: "third-party sharing",
    PreferenceDimension.DATA_RETENTION: "data retention and deletion",
    PreferenceDimension.USER_RIGHTS: "user rights and control",
    PreferenceDimension.SECONDARY_USE_PROFILING: "secondary use, AI processing, and profiling",
    PreferenceDimension.INTERNATIONAL_TRANSFERS: "international data transfers",
}

_PURPOSE_LABELS: dict[PracticePurpose, str] = {
    PracticePurpose.ESSENTIAL_SERVICE: "essential service operation",
    PracticePurpose.SERVICE_DELIVERY: "service delivery",
    PracticePurpose.ORDER_FULFILMENT: "order fulfilment and delivery",
    PracticePurpose.SECURITY_FRAUD: "security and fraud prevention",
    PracticePurpose.ANALYTICS: "analytics and service measurement",
    PracticePurpose.PERSONALISATION: "content or product personalisation",
    PracticePurpose.ADVERTISING: "targeted or cross-platform advertising",
    PracticePurpose.BEHAVIOURAL_ADVERTISING: "behavioural advertising",
    PracticePurpose.DATA_BROKERAGE: "data sale or brokerage",
    PracticePurpose.AI_TRAINING: "AI model training",
    PracticePurpose.MODEL_TRAINING: "model training",
    PracticePurpose.CROSS_BORDER: "cross-border data transfer",
    PracticePurpose.USER_CONTROL: "access, export, and deletion controls",
    PracticePurpose.UNSPECIFIED: "unspecified purposes",
}

_RECIPIENT_LABELS: dict[RecipientType, str] = {
    RecipientType.NONE: "first-party service only",
    RecipientType.ESSENTIAL_PROCESSORS: "essential service processors",
    RecipientType.PAYMENT_PROCESSOR: "payment processors",
    RecipientType.DELIVERY_PROVIDER: "delivery providers",
    RecipientType.AFFILIATES: "corporate affiliates",
    RecipientType.ANALYTICS_PARTNERS: "analytics partners",
    RecipientType.ADVERTISING_PARTNERS: "advertising partners",
    RecipientType.ADVERTISING_PARTNER: "advertising partners",
    RecipientType.DATA_BROKERS: "data brokers",
    RecipientType.AI_PROVIDER: "AI service providers",
    RecipientType.PUBLIC_AUTHORITIES: "public authorities",
    RecipientType.UNSPECIFIED: "unspecified third parties",
}

_EQUIVALENT_PURPOSES: dict[PracticePurpose, frozenset[PracticePurpose]] = {
    PracticePurpose.SERVICE_DELIVERY: frozenset(
        {
            PracticePurpose.SERVICE_DELIVERY,
            PracticePurpose.ORDER_FULFILMENT,
            PracticePurpose.ESSENTIAL_SERVICE,
        }
    ),
    PracticePurpose.ORDER_FULFILMENT: frozenset(
        {PracticePurpose.ORDER_FULFILMENT, PracticePurpose.SERVICE_DELIVERY}
    ),
    PracticePurpose.ESSENTIAL_SERVICE: frozenset(
        {PracticePurpose.ESSENTIAL_SERVICE, PracticePurpose.SERVICE_DELIVERY}
    ),
    PracticePurpose.ADVERTISING: frozenset(
        {PracticePurpose.ADVERTISING, PracticePurpose.BEHAVIOURAL_ADVERTISING}
    ),
    PracticePurpose.BEHAVIOURAL_ADVERTISING: frozenset(
        {PracticePurpose.BEHAVIOURAL_ADVERTISING, PracticePurpose.ADVERTISING}
    ),
    PracticePurpose.AI_TRAINING: frozenset(
        {PracticePurpose.AI_TRAINING, PracticePurpose.MODEL_TRAINING}
    ),
    PracticePurpose.MODEL_TRAINING: frozenset(
        {PracticePurpose.MODEL_TRAINING, PracticePurpose.AI_TRAINING}
    ),
}

_EQUIVALENT_RECIPIENTS: dict[RecipientType, frozenset[RecipientType]] = {
    RecipientType.ESSENTIAL_PROCESSORS: frozenset(
        {
            RecipientType.ESSENTIAL_PROCESSORS,
            RecipientType.PAYMENT_PROCESSOR,
            RecipientType.DELIVERY_PROVIDER,
        }
    ),
    RecipientType.ADVERTISING_PARTNERS: frozenset(
        {RecipientType.ADVERTISING_PARTNERS, RecipientType.ADVERTISING_PARTNER}
    ),
    RecipientType.ADVERTISING_PARTNER: frozenset(
        {RecipientType.ADVERTISING_PARTNER, RecipientType.ADVERTISING_PARTNERS}
    ),
}


def _purpose_matches(entry_purpose: PracticePurpose, practice_purpose: PracticePurpose | None) -> bool:
    if practice_purpose is None:
        return False
    allowed = _EQUIVALENT_PURPOSES.get(entry_purpose, frozenset({entry_purpose}))
    return practice_purpose in allowed


def _recipient_matches(entry_recipient: RecipientType, practice_recipient: RecipientType | None) -> bool:
    if practice_recipient is None:
        return False
    allowed = _EQUIVALENT_RECIPIENTS.get(entry_recipient, frozenset({entry_recipient}))
    return practice_recipient in allowed


# ── Context matching & specificity helpers ────────────────────────────────────


def _build_question_key(
    dimension: PreferenceDimension,
    scope: PreferenceScope,
    context: PracticeContext | None,
) -> str:
    if scope == PreferenceScope.GENERAL or context is None or not context.has_context_axes:
        return f"{dimension.value}:general"
    if context.context_key:
        return f"{dimension.value}:ctx:{context.context_key}"
    parts = [
        dimension.value,
        context.purpose.value if context.purpose else "*",
        context.recipient.value if context.recipient else "*",
        context.data_category.value if context.data_category else "*",
    ]
    return ":".join(parts)


def _contextual_match_specificity(
    entry: PreferenceEntry,
    practice: PolicyPractice,
) -> int | None:
    """Return specificity score (>0) if *entry* matches *practice* context, else None."""
    if entry.scope != PreferenceScope.CONTEXTUAL or entry.context is None:
        return None
    ec = entry.context
    pc = practice.context

    if ec.policy_scope_id is not None and ec.policy_scope_id != practice.policy_id:
        return None

    if pc is None:
        return None

    # Exact context_key match (highest specificity when other specified axes agree).
    score = 0
    if ec.context_key is not None:
        if pc.context_key != ec.context_key:
            return None
        score += 10

    if ec.purpose is not None:
        if not _purpose_matches(ec.purpose, pc.purpose):
            return None
        score += 4

    if ec.recipient is not None:
        if not _recipient_matches(ec.recipient, pc.recipient):
            return None
        score += 3

    if ec.data_category is not None:
        if pc.data_category != ec.data_category:
            return None
        score += 2

    if ec.policy_scope_id is not None:
        score += 5

    return score if score > 0 else None


def _is_material_variation_for_general(
    general_entry: PreferenceEntry,
    practice: PolicyPractice,
) -> tuple[bool, str | None]:
    """Determine if *practice* is a materially new variation not covered by *general_entry*."""
    pc = practice.context
    if pc is None:
        return False, None

    level = general_entry.level
    dim = practice.dimension

    if level == PreferenceLevel.STRICT:
        # A strict general rejection covers both routine and escalated practices
        # within the same dimension (e.g. rejecting targeted ads covers ad partners).
        return False, None

    if level == PreferenceLevel.BALANCED:
        # Balanced means acceptable for essential/operational processing only.
        # Escalated commercial/secondary practices require targeted clarification.
        if pc.purpose in _ESCALATED_PURPOSES or pc.recipient in _ESCALATED_RECIPIENTS:
            purpose_desc = _PURPOSE_LABELS.get(pc.purpose, "this purpose") if pc.purpose else "third-party commercial use"
            return (
                True,
                f"Existing balanced preference for {_DIMENSION_LABELS[dim]} covers essential "
                f"operations, but the policy discloses {purpose_desc}.",
            )
        if pc.data_category == DataCategory.SENSITIVE_DATA:
            return (
                True,
                f"Existing balanced preference for {_DIMENSION_LABELS[dim]} does not explicitly "
                "cover sensitive personal data.",
            )
        if pc.purpose == PracticePurpose.UNSPECIFIED and pc.recipient not in _ESSENTIAL_RECIPIENTS:
            return (
                True,
                f"Existing balanced preference for {_DIMENSION_LABELS[dim]} is limited to essential "
                "processing, while this policy discloses non-essential or unspecified recipients.",
            )
        return False, None

    if level == PreferenceLevel.RELAXED:
        # Broad relaxed comfort within a dimension does not automatically imply comfort
        # with data brokerage, AI training (outside secondary_use_profiling), or sensitive data.
        if pc.purpose == PracticePurpose.DATA_BROKERAGE or pc.recipient == RecipientType.DATA_BROKERS:
            return (
                True,
                f"Existing relaxed preference for {_DIMENSION_LABELS[dim]} does not automatically "
                "cover selling or brokering data.",
            )
        if (
            pc.purpose in (PracticePurpose.AI_TRAINING, PracticePurpose.MODEL_TRAINING)
            and dim != PreferenceDimension.SECONDARY_USE_PROFILING
        ):
            return (
                True,
                f"Existing relaxed preference for {_DIMENSION_LABELS[dim]} does not explicitly "
                "cover AI model training.",
            )
        if pc.data_category == DataCategory.SENSITIVE_DATA:
            return (
                True,
                f"Existing relaxed preference for {_DIMENSION_LABELS[dim]} does not explicitly "
                "cover sensitive personal data.",
            )
        return False, None

    return False, None


def _describe_context(context: PracticeContext | None) -> str:
    if context is None or not context.has_context_axes:
        return "this practice"
    parts: list[str] = []
    if context.data_category and context.data_category != DataCategory.UNSPECIFIED:
        parts.append(context.data_category.value.replace("_", " "))
    if context.purpose and context.purpose != PracticePurpose.UNSPECIFIED:
        parts.append(f"for {_PURPOSE_LABELS[context.purpose]}")
    if context.recipient and context.recipient not in (RecipientType.NONE, RecipientType.UNSPECIFIED):
        parts.append(f"with {_RECIPIENT_LABELS[context.recipient]}")
    if not parts and context.context_key:
        parts.append(context.context_key.replace("_", " ").replace(":", " / "))
    return " ".join(parts) if parts else "this practice"


def _make_follow_up_question(
    *,
    dimension: PreferenceDimension,
    scope: PreferenceScope,
    practice: PolicyPractice,
    reason: str,
) -> FollowUpQuestion:
    context = practice.context if scope == PreferenceScope.CONTEXTUAL else None
    key = _build_question_key(dimension, scope, context)
    dim_label = _DIMENSION_LABELS[dimension]

    if scope == PreferenceScope.CONTEXTUAL and context is not None:
        ctx_desc = _describe_context(context)
        prompt = (
            f"This policy describes {dim_label} {ctx_desc}. "
            "What is your comfort level for this specific use?"
        )
    else:
        prompt = (
            f"How strict are your privacy preferences regarding {dim_label}?"
        )

    return FollowUpQuestion(
        question_key=key,
        dimension=dimension,
        scope=scope,
        prompt=prompt,
        reason=reason,
        suggested_context=context,
        related_practice_ids=[practice.practice_id],
    )


def _select_best_general_entry(
    entries: list[PreferenceEntry],
) -> PreferenceEntry | None:
    generals = [e for e in entries if e.scope == PreferenceScope.GENERAL]
    if not generals:
        return None
    # Deterministic latest-updated selection; preserve list order on equal timestamps.
    return max(enumerate(generals), key=lambda item: (item[1].updated_at, item[0]))[1]


def _select_best_contextual_entry(
    entries: list[PreferenceEntry],
    practice: PolicyPractice,
) -> PreferenceEntry | None:
    scored: list[tuple[int, datetime, int, PreferenceEntry]] = []
    for idx, entry in enumerate(entries):
        spec = _contextual_match_specificity(entry, practice)
        if spec is not None:
            scored.append((spec, entry.updated_at, idx, entry))
    if not scored:
        return None
    scored.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    return scored[0][3]


# ── Public evaluation API ─────────────────────────────────────────────────────


def evaluate_practice_coverage(
    profile: PreferenceProfile,
    practice: PolicyPractice,
) -> PracticeCoverageResult:
    """Evaluate deterministically whether *practice* is covered by *profile*."""
    # 1. Check unsupported / unmapped dimension first.
    if practice.dimension is None:
        return PracticeCoverageResult(
            practice_id=practice.practice_id,
            coverage_status=CoverageStatus.UNSUPPORTED_PRACTICE,
            is_covered=False,
            matched_preference=None,
            needs_follow_up=False,
            follow_up_question=None,
            reason=(
                f"Practice '{practice.title}' does not map to a supported user "
                "preference dimension."
            ),
            dimension=None,
            context=practice.context,
        )

    dim = practice.dimension
    dim_label = _DIMENSION_LABELS[dim]

    # 2. Guard against unestablished, absent, or non-factual policy claims.
    if not practice.is_established or practice.disclosure_status in (
        DisclosureStatus.NOT_MENTIONED,
        DisclosureStatus.UNCERTAIN,
    ):
        return PracticeCoverageResult(
            practice_id=practice.practice_id,
            coverage_status=CoverageStatus.INSUFFICIENT_POLICY_INFO,
            is_covered=False,
            matched_preference=None,
            needs_follow_up=False,
            follow_up_question=None,
            reason=(
                f"Policy does not clearly establish '{practice.title}' "
                f"(status: {practice.disclosure_status.value}); no preference "
                "question is generated."
            ),
            dimension=dim,
            context=practice.context,
        )

    dim_entries = [e for e in profile.entries if e.dimension == dim]
    authoritative_entries = [e for e in dim_entries if e.is_authoritative]

    # If a third-party sharing practice is explicitly evidenced as advertising
    # (and the user has no authoritative THIRD_PARTY_SHARING entry), evaluate it
    # under TARGETED_ADVERTISING so existing ad preferences are reused or an
    # advertising clarification is proposed rather than losing the ad signal.
    if (
        dim == PreferenceDimension.THIRD_PARTY_SHARING
        and not authoritative_entries
        and _is_explicit_advertising_context(practice.context)
    ):
        dim = PreferenceDimension.TARGETED_ADVERTISING
        dim_label = _DIMENSION_LABELS[dim]
        dim_entries = [e for e in profile.entries if e.dimension == dim]
        authoritative_entries = [e for e in dim_entries if e.is_authoritative]

    # 3. Check contextual preferences first (most specific wins, coexists with general).
    contextual_match = _select_best_contextual_entry(authoritative_entries, practice)
    if contextual_match is not None:
        return PracticeCoverageResult(
            practice_id=practice.practice_id,
            coverage_status=CoverageStatus.COVERED_BY_CONTEXTUAL,
            is_covered=True,
            matched_preference=contextual_match,
            needs_follow_up=False,
            follow_up_question=None,
            reason=(
                f"Reused existing contextual preference '{contextual_match.preference_id}' "
                f"({contextual_match.level.value}) for {dim_label}."
            ),
            dimension=dim,
            context=practice.context,
        )

    # 4. Check broad general preference for the dimension.
    general_match = _select_best_general_entry(authoritative_entries)
    if general_match is not None:
        is_variation, variation_reason = _is_material_variation_for_general(
            general_match, practice
        )
        if not is_variation:
            return PracticeCoverageResult(
                practice_id=practice.practice_id,
                coverage_status=CoverageStatus.COVERED_BY_GENERAL,
                is_covered=True,
                matched_preference=general_match,
                needs_follow_up=False,
                follow_up_question=None,
                reason=(
                    f"Reused existing general preference '{general_match.preference_id}' "
                    f"({general_match.level.value}) for {dim_label}."
                ),
                dimension=dim,
                context=practice.context,
            )

        scope = (
            PreferenceScope.CONTEXTUAL
            if practice.context is not None and practice.context.has_context_axes
            else PreferenceScope.GENERAL
        )
        question = _make_follow_up_question(
            dimension=dim,
            scope=scope,
            practice=practice,
            reason=variation_reason or f"Materially new variation in {dim_label}.",
        )
        suppressed = question.question_key in profile.dismissed_question_keys
        return PracticeCoverageResult(
            practice_id=practice.practice_id,
            coverage_status=CoverageStatus.MATERIAL_NEW_VARIATION,
            is_covered=False,
            matched_preference=None,
            needs_follow_up=not suppressed,
            follow_up_question=None if suppressed else question,
            reason=variation_reason or f"Materially new variation in {dim_label}.",
            dimension=dim,
            context=practice.context,
        )

    # 5. No authoritative general entry and no matching contextual entry:
    # check if the user already provided contextual answer(s) for a DIFFERENT context.
    other_contextual = [
        e for e in authoritative_entries if e.scope == PreferenceScope.CONTEXTUAL
    ]
    if other_contextual and practice.context is not None and practice.context.has_context_axes:
        # If the user already answered for essential processing in this dimension and
        # the new practice is also strictly essential, or vice versa, distinguish clearly.
        existing_desc = _describe_context(other_contextual[0].context)
        new_desc = _describe_context(practice.context)
        reason = (
            f"Existing preference in {dim_label} only covers {existing_desc}; "
            f"this policy introduces a materially different context ({new_desc})."
        )
        question = _make_follow_up_question(
            dimension=dim,
            scope=PreferenceScope.CONTEXTUAL,
            practice=practice,
            reason=reason,
        )
        suppressed = question.question_key in profile.dismissed_question_keys
        return PracticeCoverageResult(
            practice_id=practice.practice_id,
            coverage_status=CoverageStatus.MATERIAL_NEW_VARIATION,
            is_covered=False,
            matched_preference=None,
            needs_follow_up=not suppressed,
            follow_up_question=None if suppressed else question,
            reason=reason,
            dimension=dim,
            context=practice.context,
        )

    # 6. Unanswered / unsure / unconfirmed suggestion — never treated as consent.
    unsure_entries = [e for e in dim_entries if e.level == PreferenceLevel.UNSURE]
    suggested_only = [
        e for e in dim_entries if e.source == PreferenceSource.SUGGESTED_INFERRED and e.is_answered
    ]
    if unsure_entries:
        reason = (
            f"Preference for {dim_label} is marked 'unsure'; not treated as consent."
        )
    elif suggested_only:
        reason = (
            f"Only an unconfirmed suggested/inferred preference exists for {dim_label}; "
            "explicit user confirmation is required."
        )
    else:
        reason = f"No preference has been answered for {dim_label}."

    question = _make_follow_up_question(
        dimension=dim,
        scope=PreferenceScope.GENERAL,
        practice=practice,
        reason=reason,
    )
    suppressed = question.question_key in profile.dismissed_question_keys
    return PracticeCoverageResult(
        practice_id=practice.practice_id,
        coverage_status=CoverageStatus.UNANSWERED,
        is_covered=False,
        matched_preference=None,
        needs_follow_up=not suppressed,
        follow_up_question=None if suppressed else question,
        reason=reason,
        dimension=dim,
        context=practice.context,
    )


def evaluate_policy_coverage(
    profile: PreferenceProfile,
    practices: list[PolicyPractice],
) -> PolicyCoverageReport:
    """Evaluate all *practices* against *profile* and deduplicate follow-up questions."""
    evaluations: list[PracticeCoverageResult] = []
    questions_by_key: dict[str, FollowUpQuestion] = {}

    covered_count = 0
    unanswered_count = 0
    clarification_count = 0
    unresolved_count = 0

    for practice in practices:
        result = evaluate_practice_coverage(profile, practice)
        evaluations.append(result)

        if result.coverage_status in (
            CoverageStatus.COVERED_BY_CONTEXTUAL,
            CoverageStatus.COVERED_BY_GENERAL,
        ):
            covered_count += 1
        elif result.coverage_status == CoverageStatus.UNANSWERED:
            unanswered_count += 1
        elif result.coverage_status == CoverageStatus.MATERIAL_NEW_VARIATION:
            clarification_count += 1
        else:
            unresolved_count += 1

        if result.needs_follow_up and result.follow_up_question is not None:
            q = result.follow_up_question
            existing = questions_by_key.get(q.question_key)
            if existing is None:
                questions_by_key[q.question_key] = q
            else:
                for pid in q.related_practice_ids:
                    if pid not in existing.related_practice_ids:
                        existing.related_practice_ids.append(pid)

    return PolicyCoverageReport(
        profile_id=profile.profile_id,
        schema_version=profile.schema_version,
        evaluations=evaluations,
        proposed_questions=list(questions_by_key.values()),
        covered_count=covered_count,
        unanswered_count=unanswered_count,
        clarification_count=clarification_count,
        unresolved_count=unresolved_count,
    )


_EXPLICIT_AD_PURPOSES: frozenset[PracticePurpose] = frozenset(
    {
        PracticePurpose.ADVERTISING,
        PracticePurpose.BEHAVIOURAL_ADVERTISING,
    }
)
_EXPLICIT_AD_RECIPIENTS: frozenset[RecipientType] = frozenset(
    {
        RecipientType.ADVERTISING_PARTNER,
        RecipientType.ADVERTISING_PARTNERS,
    }
)


def _is_explicit_advertising_context(ctx: PracticeContext | None) -> bool:
    if ctx is None:
        return False
    return (
        ctx.purpose in _EXPLICIT_AD_PURPOSES
        or ctx.recipient in _EXPLICIT_AD_RECIPIENTS
    )


_ADVERTISING_PURPOSES: frozenset[PracticePurpose] = frozenset(
    {
        PracticePurpose.ADVERTISING,
        PracticePurpose.BEHAVIOURAL_ADVERTISING,
        PracticePurpose.DATA_BROKERAGE,
    }
)
_NON_AD_OPERATIONAL_PURPOSES: frozenset[PracticePurpose] = frozenset(
    {
        PracticePurpose.ESSENTIAL_SERVICE,
        PracticePurpose.SERVICE_DELIVERY,
        PracticePurpose.ORDER_FULFILMENT,
        PracticePurpose.SECURITY_FRAUD,
        PracticePurpose.ANALYTICS,
    }
)
_SECONDARY_USE_PURPOSES: frozenset[PracticePurpose] = frozenset(
    {
        PracticePurpose.PERSONALISATION,
        PracticePurpose.AI_TRAINING,
        PracticePurpose.MODEL_TRAINING,
    }
)


def resolve_preference_dimension(
    finding: PolicyFinding,
    *,
    context_override: PracticeContext | None = None,
) -> PreferenceDimension | None:
    """Resolve an M2 PolicyFinding to its most appropriate PreferenceDimension.

    Uses structured context first so location/device tracking and functional
    cookies are not blindly collapsed into targeted advertising.
    """
    ctx = context_override or finding.context
    cat = finding.category

    if ctx is not None:
        # Location or device tracking is its own dimension unless it is pure third-party sharing
        # without location-tracking scope; when collection/cookies/use involve location_device,
        # route directly to LOCATION_DEVICE_TRACKING.
        if (
            ctx.data_category == DataCategory.LOCATION_DEVICE
            and cat
            in (
                FindingCategory.DATA_COLLECTION,
                FindingCategory.COOKIES_TRACKING,
                FindingCategory.DATA_USE,
            )
        ):
            return PreferenceDimension.LOCATION_DEVICE_TRACKING

        if cat == FindingCategory.COOKIES_TRACKING:
            if (
                ctx.purpose in _ADVERTISING_PURPOSES
                or ctx.recipient in _ESCALATED_RECIPIENTS
            ):
                return PreferenceDimension.TARGETED_ADVERTISING
            if ctx.purpose in _SECONDARY_USE_PURPOSES:
                return PreferenceDimension.SECONDARY_USE_PROFILING
            if ctx.purpose in _NON_AD_OPERATIONAL_PURPOSES:
                return PreferenceDimension.DATA_COLLECTION

        if (
            cat in (FindingCategory.DATA_USE, FindingCategory.DATA_COLLECTION)
            and _is_explicit_advertising_context(ctx)
        ):
            return PreferenceDimension.TARGETED_ADVERTISING

        if (
            cat == FindingCategory.DATA_COLLECTION
            and ctx.purpose in (PracticePurpose.AI_TRAINING, PracticePurpose.MODEL_TRAINING)
        ):
            return PreferenceDimension.SECONDARY_USE_PROFILING

    return CATEGORY_TO_PREFERENCE_DIMENSION.get(cat)


def finding_to_policy_practice(
    finding: PolicyFinding,
    *,
    policy_id: str | None = None,
    context: PracticeContext | None = None,
) -> PolicyPractice:
    """Convert an M2 PolicyFinding into a PolicyPractice without modifying M2 schemas."""
    resolved_context = context if context is not None else finding.context
    return PolicyPractice(
        practice_id=finding.finding_id,
        title=finding.title,
        dimension=resolve_preference_dimension(finding, context_override=resolved_context),
        raw_category=finding.category,
        disclosure_status=finding.disclosure_status,
        context=resolved_context,
        policy_id=policy_id,
        is_established=bool(finding.evidence),
        evidence_quotes=[ev.quote for ev in finding.evidence],
    )


def practices_from_analysis(
    analysis: AnalysisResult,
    *,
    policy_id: str | None = None,
) -> list[PolicyPractice]:
    """Build PolicyPractice objects from verified findings in an M2 AnalysisResult."""
    return [
        finding_to_policy_practice(finding, policy_id=policy_id)
        for finding in analysis.findings
    ]
