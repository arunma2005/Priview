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


class PracticeStance(str, Enum):
    """Privacy implication classification of a disclosed policy practice."""

    PROTECTIVE = "protective"
    NECESSARY_OR_STANDARD = "necessary_or_standard"
    INTRUSIVE_OR_BROAD = "intrusive_or_broad"
    UNCLEAR = "unclear"


class PracticePurpose(str, Enum):
    """Controlled vocabulary of processing/sharing purposes disclosed by a policy."""

    ESSENTIAL_SERVICE = "essential_service"
    SERVICE_DELIVERY = "service_delivery"
    ORDER_FULFILMENT = "order_fulfilment"
    SECURITY_FRAUD = "security_fraud"
    ANALYTICS = "analytics"
    PERSONALISATION = "personalisation"
    ADVERTISING = "advertising"
    BEHAVIOURAL_ADVERTISING = "behavioural_advertising"
    DATA_BROKERAGE = "data_brokerage"
    AI_TRAINING = "ai_training"
    MODEL_TRAINING = "model_training"
    CROSS_BORDER = "cross_border"
    USER_CONTROL = "user_control"
    UNSPECIFIED = "unspecified"


class RecipientType(str, Enum):
    """Controlled vocabulary of data recipients."""

    NONE = "none"
    ESSENTIAL_PROCESSORS = "essential_processors"
    PAYMENT_PROCESSOR = "payment_processor"
    DELIVERY_PROVIDER = "delivery_provider"
    AFFILIATES = "affiliates"
    ANALYTICS_PARTNERS = "analytics_partners"
    ADVERTISING_PARTNERS = "advertising_partners"
    ADVERTISING_PARTNER = "advertising_partner"
    DATA_BROKERS = "data_brokers"
    AI_PROVIDER = "ai_provider"
    PUBLIC_AUTHORITIES = "public_authorities"
    UNSPECIFIED = "unspecified"


class DataCategory(str, Enum):
    """Controlled vocabulary of personal data categories."""

    ACCOUNT_CONTACT = "account_contact"
    PAYMENT_BILLING = "payment_billing"
    USAGE_BROWSING = "usage_browsing"
    LOCATION_DEVICE = "location_device"
    SENSITIVE_DATA = "sensitive_data"
    COMMUNICATIONS_CONTENT = "communications_content"
    GENERAL_PERSONAL = "general_personal"
    UNSPECIFIED = "unspecified"


class PracticeContext(BaseModel):
    """Structured context describing a specific practice or scoped preference."""

    purpose: PracticePurpose | None = None
    recipient: RecipientType | None = None
    data_category: DataCategory | None = None
    context_key: str | None = Field(default=None, min_length=1, max_length=120)
    policy_scope_id: str | None = Field(default=None, min_length=1, max_length=120)

    @model_validator(mode="after")
    def _clean_identifiers(self) -> PracticeContext:
        if self.context_key is not None:
            cleaned = self.context_key.strip()
            self.context_key = cleaned or None
        if self.policy_scope_id is not None:
            cleaned_scope = self.policy_scope_id.strip()
            self.policy_scope_id = cleaned_scope or None
        return self

    @property
    def has_context_axes(self) -> bool:
        """Return True if at least one structural context axis or key is specified."""
        return any(
            v is not None
            for v in (
                self.purpose,
                self.recipient,
                self.data_category,
                self.context_key,
            )
        )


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
    practice_stance: PracticeStance = PracticeStance.UNCLEAR
    context: PracticeContext | None = None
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
