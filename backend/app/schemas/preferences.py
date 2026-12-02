"""Pydantic schemas for privacy preference profiles and deterministic coverage results (M3.1)."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.analysis import (
    DataCategory,
    DisclosureStatus,
    FindingCategory,
    PracticeContext,
    PracticePurpose,
    RecipientType,
)

PREFERENCE_SCHEMA_VERSION = 1


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class PreferenceDimension(str, Enum):
    """Supported user privacy preference dimensions."""

    DATA_COLLECTION = "data_collection"
    LOCATION_DEVICE_TRACKING = "location_device_tracking"
    TARGETED_ADVERTISING = "targeted_advertising"
    THIRD_PARTY_SHARING = "third_party_sharing"
    DATA_RETENTION = "data_retention"
    USER_RIGHTS = "user_rights"
    SECONDARY_USE_PROFILING = "secondary_use_profiling"
    INTERNATIONAL_TRANSFERS = "international_transfers"


CORE_PREFERENCE_DIMENSIONS: tuple[PreferenceDimension, ...] = (
    PreferenceDimension.DATA_COLLECTION,
    PreferenceDimension.LOCATION_DEVICE_TRACKING,
    PreferenceDimension.TARGETED_ADVERTISING,
    PreferenceDimension.THIRD_PARTY_SHARING,
    PreferenceDimension.DATA_RETENTION,
    PreferenceDimension.USER_RIGHTS,
)

ADVANCED_PREFERENCE_DIMENSIONS: tuple[PreferenceDimension, ...] = (
    PreferenceDimension.SECONDARY_USE_PROFILING,
    PreferenceDimension.INTERNATIONAL_TRANSFERS,
)


class PreferenceLevel(str, Enum):
    """User comfort / strictness stance for a privacy dimension or context."""

    STRICT = "strict"
    BALANCED = "balanced"
    RELAXED = "relaxed"
    UNSURE = "unsure"


class PreferenceSource(str, Enum):
    """Origin metadata distinguishing authoritative user choices from unconfirmed suggestions."""

    EXPLICIT_USER = "explicit_user"
    CONFIRMED_PRESET = "confirmed_preset"
    POLICY_CLARIFICATION = "policy_clarification"
    SUGGESTED_INFERRED = "suggested_inferred"


AUTHORITATIVE_SOURCES: frozenset[PreferenceSource] = frozenset(
    {
        PreferenceSource.EXPLICIT_USER,
        PreferenceSource.CONFIRMED_PRESET,
        PreferenceSource.POLICY_CLARIFICATION,
    }
)


class PreferenceScope(str, Enum):
    """Whether a preference applies broadly to a dimension or to a specific context."""

    GENERAL = "general"
    CONTEXTUAL = "contextual"


class PreferenceEntry(BaseModel):
    """A single general or contextual preference record inside a user's profile."""

    preference_id: str = Field(min_length=1, max_length=80)
    dimension: PreferenceDimension
    level: PreferenceLevel | None = None
    source: PreferenceSource = PreferenceSource.EXPLICIT_USER
    scope: PreferenceScope = PreferenceScope.GENERAL
    context: PracticeContext | None = None
    note: str | None = Field(default=None, max_length=400)
    updated_at: datetime = Field(default_factory=_utc_now)

    @model_validator(mode="after")
    def _validate_scope_and_context(self) -> PreferenceEntry:
        if self.scope == PreferenceScope.CONTEXTUAL:
            if self.context is None or not self.context.has_context_axes:
                raise ValueError(
                    "Contextual preferences must specify at least one context field "
                    "(purpose, recipient, data_category, or context_key)."
                )
        if self.scope == PreferenceScope.GENERAL and self.context is not None:
            if self.context.has_context_axes or self.context.policy_scope_id is not None:
                raise ValueError(
                    "General preferences must not attach contextual scoping fields."
                )
        return self

    @property
    def is_answered(self) -> bool:
        """Return True only when an explicit stance (not None or unsure) is present."""
        return self.level is not None and self.level != PreferenceLevel.UNSURE

    @property
    def is_authoritative(self) -> bool:
        """Return True only for answered preferences originating from user confirmation.

        Unconfirmed suggestions (``suggested_inferred``), ``unsure``, and ``None``
        are never treated as authoritative user preferences or consent.
        """
        return self.is_answered and self.source in AUTHORITATIVE_SOURCES

    def allows_unrestricted_use(self) -> bool:
        """Explicit guardrail: unanswered/unsure/inferred entries never imply consent."""
        return self.is_authoritative and self.level == PreferenceLevel.RELAXED


class PreferenceProfile(BaseModel):
    """Versioned, local-first user privacy preference profile."""

    schema_version: int = Field(default=PREFERENCE_SCHEMA_VERSION, ge=1)
    profile_id: str = Field(default="local-default", min_length=1, max_length=80)
    entries: list[PreferenceEntry] = Field(default_factory=list)
    dismissed_question_keys: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=_utc_now)
    updated_at: datetime = Field(default_factory=_utc_now)

    @field_validator("schema_version")
    @classmethod
    def _validate_schema_version(cls, value: int) -> int:
        if value != PREFERENCE_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported PreferenceProfile schema_version {value}; "
                f"expected {PREFERENCE_SCHEMA_VERSION}."
            )
        return value

    @model_validator(mode="after")
    def _validate_unique_preference_ids(self) -> PreferenceProfile:
        seen: set[str] = set()
        for entry in self.entries:
            if entry.preference_id in seen:
                raise ValueError(
                    f"Duplicate preference_id '{entry.preference_id}' in profile."
                )
            seen.add(entry.preference_id)
        return self


class PolicyPractice(BaseModel):
    """Normalized representation of a privacy practice extracted from a policy."""

    practice_id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=200)
    dimension: PreferenceDimension | None = None
    raw_category: FindingCategory | str | None = None
    disclosure_status: DisclosureStatus = DisclosureStatus.DISCLOSED
    context: PracticeContext | None = None
    policy_id: str | None = Field(default=None, min_length=1, max_length=120)
    is_established: bool = True
    evidence_quotes: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class CoverageStatus(str, Enum):
    """Deterministic outcome of evaluating a practice against a PreferenceProfile."""

    COVERED_BY_CONTEXTUAL = "covered_by_contextual"
    COVERED_BY_GENERAL = "covered_by_general"
    UNANSWERED = "unanswered"
    MATERIAL_NEW_VARIATION = "material_new_variation"
    INSUFFICIENT_POLICY_INFO = "insufficient_policy_info"
    UNSUPPORTED_PRACTICE = "unsupported_practice"


class FollowUpQuestion(BaseModel):
    """Targeted preference or clarification question proposed when coverage is missing."""

    question_key: str = Field(min_length=1, max_length=160)
    dimension: PreferenceDimension
    scope: PreferenceScope
    prompt: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    suggested_context: PracticeContext | None = None
    options: list[PreferenceLevel] = Field(
        default_factory=lambda: [
            PreferenceLevel.STRICT,
            PreferenceLevel.BALANCED,
            PreferenceLevel.RELAXED,
            PreferenceLevel.UNSURE,
        ]
    )
    related_practice_ids: list[str] = Field(default_factory=list)


class PracticeCoverageResult(BaseModel):
    """Evaluation outcome for a single disclosed policy practice."""

    practice_id: str = Field(min_length=1)
    coverage_status: CoverageStatus
    is_covered: bool
    matched_preference: PreferenceEntry | None = None
    needs_follow_up: bool
    follow_up_question: FollowUpQuestion | None = None
    reason: str = Field(min_length=1)
    dimension: PreferenceDimension | None = None
    context: PracticeContext | None = None

    @model_validator(mode="after")
    def _validate_coverage_invariants(self) -> PracticeCoverageResult:
        if self.is_covered and self.matched_preference is None:
            raise ValueError("Covered evaluation must include matched_preference.")
        if not self.is_covered and self.matched_preference is not None:
            raise ValueError("Uncovered evaluation must not attach matched_preference.")
        if self.needs_follow_up and self.follow_up_question is None:
            raise ValueError("Follow-up evaluation must include follow_up_question.")
        return self


class PolicyCoverageReport(BaseModel):
    """Aggregated preference coverage and deduplicated follow-up questions for a policy."""

    profile_id: str
    schema_version: int
    evaluations: list[PracticeCoverageResult] = Field(default_factory=list)
    proposed_questions: list[FollowUpQuestion] = Field(default_factory=list)
    covered_count: int = Field(ge=0)
    unanswered_count: int = Field(ge=0)
    clarification_count: int = Field(ge=0)
    unresolved_count: int = Field(ge=0)
