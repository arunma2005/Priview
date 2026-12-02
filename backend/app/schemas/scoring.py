"""Pydantic schemas for explainable Privacy Safety Score and Personal Privacy Fit Score (M3.2)."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.analysis import (
    AnalysisResult,
    DisclosureStatus,
    EvidenceReference,
    FindingCategory,
    PracticeStance,
)
from app.schemas.document import DocumentSection
from app.schemas.preferences import PolicyCoverageReport, PreferenceProfile


class ScoreStatus(str, Enum):
    """Availability/confidence status of a calculated score."""

    COMPUTED = "computed"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    UNANSWERED = "unanswered"


class AlignmentResult(str, Enum):
    """Alignment between a user preference dimension and disclosed policy practices."""

    ALIGNED = "aligned"
    PARTIAL_OR_UNCLEAR = "partial_or_unclear"
    CONFLICT = "conflict"
    SKIPPED = "skipped"


class ScoreFactor(BaseModel):
    """A single explainable component contributing to a Privacy Safety or Fit score."""

    dimension: str = Field(min_length=1)
    label: str = Field(min_length=1)
    category: FindingCategory | None = None
    practice_stance: PracticeStance | None = None
    disclosure_status: DisclosureStatus | None = None
    alignment: AlignmentResult | None = None
    points_awarded: float = Field(ge=0.0)
    max_points: float = Field(ge=0.0)
    explanation: str = Field(min_length=1)
    finding_ids: list[str] = Field(default_factory=list)
    evidence: list[EvidenceReference] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_bounds(self) -> ScoreFactor:
        if self.points_awarded > self.max_points + 1e-6:
            raise ValueError("points_awarded cannot exceed max_points.")
        return self


class PrivacySafetyScore(BaseModel):
    """Preference-independent score evaluating a policy's privacy practices."""

    score: int | None = Field(default=None, ge=0, le=100)
    status: ScoreStatus
    explanation: str = Field(min_length=1)
    evaluated_dimensions: list[str] = Field(default_factory=list)
    skipped_dimensions: list[str] = Field(default_factory=list)
    factors: list[ScoreFactor] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_status_and_score(self) -> PrivacySafetyScore:
        if self.status == ScoreStatus.COMPUTED and self.score is None:
            raise ValueError("Computed score must include numeric score.")
        if self.status != ScoreStatus.COMPUTED and self.score is not None:
            raise ValueError("Non-computed score must have score=None.")
        return self


class PersonalPrivacyFitScore(BaseModel):
    """Preference-dependent score measuring alignment with a user's PreferenceProfile."""

    score: int | None = Field(default=None, ge=0, le=100)
    status: ScoreStatus
    explanation: str = Field(min_length=1)
    profile_id: str = Field(min_length=1)
    evaluated_dimensions: list[str] = Field(default_factory=list)
    skipped_dimensions: list[str] = Field(default_factory=list)
    factors: list[ScoreFactor] = Field(default_factory=list)
    coverage_report: PolicyCoverageReport | None = None

    @model_validator(mode="after")
    def _validate_status_and_score(self) -> PersonalPrivacyFitScore:
        if self.status == ScoreStatus.COMPUTED and self.score is None:
            raise ValueError("Computed score must include numeric score.")
        if self.status != ScoreStatus.COMPUTED and self.score is not None:
            raise ValueError("Non-computed score must have score=None.")
        return self


class PolicyScoringResult(BaseModel):
    """Combined container keeping Safety Score and Personal Fit Score strictly separate."""

    safety_score: PrivacySafetyScore
    fit_score: PersonalPrivacyFitScore | None = None


class ScoreAnalysisRequest(BaseModel):
    """Request body for deterministic scoring/re-scoring without invoking an LLM."""

    analysis: AnalysisResult
    source_text: str = Field(min_length=1)
    extraction_quality_ok: bool = True
    preference_profile: PreferenceProfile | None = None
    sections: list[DocumentSection] | None = None

    @field_validator("source_text")
    @classmethod
    def _source_text_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("source_text cannot be empty or whitespace-only.")
        return value


class ScoreAnalysisResponse(BaseModel):
    """Response from POST /api/v1/analysis/score."""

    safety_score: PrivacySafetyScore
    fit_score: PersonalPrivacyFitScore
    coverage_report: PolicyCoverageReport
    revalidation_warnings: list[str] = Field(default_factory=list)
