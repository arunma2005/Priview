"""Pydantic schemas for evidence-backed privacy policy analysis (Stage 1)."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field, model_validator

from app.schemas.document import ExtractionResult


class FindingCategory(str, Enum):
    """Standard privacy policy analysis categories."""

    DATA_COLLECTION = "data_collection"
    DATA_USE = "data_use"
    DATA_SHARING = "data_sharing"
    DATA_RETENTION = "data_retention"
    USER_RIGHTS = "user_rights"
    SECURITY = "security"
    COOKIES_TRACKING = "cookies_tracking"
    CHILDRENS_PRIVACY = "childrens_privacy"
    INTERNATIONAL_TRANSFERS = "international_transfers"
    POLICY_CHANGES = "policy_changes"
    CONTACT_GOVERNANCE = "contact_governance"


class DisclosureStatus(str, Enum):
    """Disclosure clarity and uncertainty status for a finding or topic."""

    DISCLOSED = "disclosed"
    VAGUE_OR_AMBIGUOUS = "vague_or_ambiguous"
    NOT_MENTIONED = "not_mentioned"
    UNCERTAIN = "uncertain"


class EvidenceReference(BaseModel):
    """A verified quotation anchored to exact character offsets and document structure."""

    quote: str = Field(min_length=1)
    start_offset: int = Field(ge=0)
    end_offset: int = Field(gt=0)
    section_id: str | None = None
    heading: str | None = None
    page: int | None = None
    occurrence_index: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _validate_offsets(self) -> EvidenceReference:
        if self.end_offset <= self.start_offset:
            raise ValueError("end_offset must be strictly greater than start_offset.")
        return self


class PolicyFinding(BaseModel):
    """A single structured finding backed by verified evidence references."""

    finding_id: str = Field(min_length=1)
    category: FindingCategory
    title: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    disclosure_status: DisclosureStatus
    evidence: list[EvidenceReference] = Field(default_factory=list)
    uncertainty_note: str | None = None


class MissingInformationDisclosure(BaseModel):
    """A privacy topic that is missing, omitted, or insufficiently disclosed."""

    category: FindingCategory
    topic: str = Field(min_length=1)
    description: str = Field(min_length=1)
    status: DisclosureStatus = DisclosureStatus.NOT_MENTIONED


class AnalysisResult(BaseModel):
    """Complete evidence-backed analysis output for a policy document."""

    document_title: str | None = None
    summary: str = Field(min_length=1)
    findings: list[PolicyFinding] = Field(default_factory=list)
    missing_disclosures: list[MissingInformationDisclosure] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class AnalyzeExtractionRequest(BaseModel):
    """Request body for analysing an already-extracted document payload."""

    extraction: ExtractionResult


class PolicyAnalysisResponse(BaseModel):
    """API response pairing extracted document structure with verified analysis."""

    extraction: ExtractionResult
    analysis: AnalysisResult
