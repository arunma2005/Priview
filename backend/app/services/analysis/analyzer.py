"""Provider-independent privacy policy analysis orchestration service (Stage 2)."""

from __future__ import annotations

from pydantic import BaseModel, Field, ValidationError, field_validator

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
from app.services.ai.base import LLMProvider
from app.services.analysis.evidence import try_verify_quotation
from app.services.analysis.prompts import (
    POLICY_ANALYSIS_SYSTEM_PROMPT,
    build_analysis_user_prompt,
)

DEFAULT_MAX_INPUT_CHARS = 200_000


# ── Explicit analysis exceptions ─────────────────────────────────────────────


class AnalysisError(Exception):
    """Base error for policy analysis failures."""


class EmptyDocumentError(AnalysisError):
    """Raised when the extracted document text is empty or whitespace-only."""


class DocumentTooLargeError(AnalysisError):
    """Raised when the extracted document exceeds the configured input limit."""


class ProviderFailureError(AnalysisError):
    """Raised when the injected LLMProvider fails during generation."""


class InvalidModelResponseError(AnalysisError):
    """Raised when the LLMProvider returns a malformed or schema-invalid payload."""


# ── Internal proposed-analysis schemas (quotations only, no offsets) ─────────


class _ProposedEvidence(BaseModel):
    quote: str = Field(min_length=1)


def _coerce_enum_or_none(value: object, enum_cls: type) -> object:
    if value is None or isinstance(value, enum_cls):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower().replace("-", "_").replace(" ", "_")
        for member in enum_cls:
            if member.value == normalized:
                return member
    return None


class _ProposedContext(BaseModel):
    purpose: PracticePurpose | None = None
    recipient: RecipientType | None = None
    data_category: DataCategory | None = None
    context_key: str | None = Field(default=None, max_length=120)

    @field_validator("purpose", mode="before")
    @classmethod
    def _coerce_purpose(cls, value: object) -> object:
        return _coerce_enum_or_none(value, PracticePurpose)

    @field_validator("recipient", mode="before")
    @classmethod
    def _coerce_recipient(cls, value: object) -> object:
        return _coerce_enum_or_none(value, RecipientType)

    @field_validator("data_category", mode="before")
    @classmethod
    def _coerce_data_category(cls, value: object) -> object:
        return _coerce_enum_or_none(value, DataCategory)

    @field_validator("context_key", mode="before")
    @classmethod
    def _clean_context_key(cls, value: object) -> str | None:
        if not isinstance(value, str):
            return None
        cleaned = value.strip()
        return cleaned or None

    def to_practice_context(self) -> PracticeContext | None:
        ctx = PracticeContext(
            purpose=self.purpose,
            recipient=self.recipient,
            data_category=self.data_category,
            context_key=self.context_key,
        )
        return ctx if ctx.has_context_axes else None


class _ProposedFinding(BaseModel):
    category: FindingCategory
    title: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    disclosure_status: DisclosureStatus
    practice_stance: PracticeStance = PracticeStance.UNCLEAR
    context: _ProposedContext | None = None
    evidence: list[_ProposedEvidence] = Field(default_factory=list)
    uncertainty_note: str | None = None

    @field_validator("practice_stance", mode="before")
    @classmethod
    def _coerce_stance(cls, value: object) -> PracticeStance:
        coerced = _coerce_enum_or_none(value, PracticeStance)
        return coerced if isinstance(coerced, PracticeStance) else PracticeStance.UNCLEAR


class _ProposedMissingDisclosure(BaseModel):
    category: FindingCategory
    topic: str = Field(min_length=1)
    description: str = Field(min_length=1)
    status: DisclosureStatus = DisclosureStatus.NOT_MENTIONED


class _ProposedAnalysisPayload(BaseModel):
    summary: str = Field(min_length=1)
    findings: list[_ProposedFinding] = Field(default_factory=list)
    missing_disclosures: list[_ProposedMissingDisclosure] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


# ── Orchestration service ────────────────────────────────────────────────────


class PolicyAnalysisService:
    """Orchestrates evidence-grounded policy analysis via an injected LLMProvider."""

    def __init__(
        self,
        llm_provider: LLMProvider,
        *,
        max_input_chars: int = DEFAULT_MAX_INPUT_CHARS,
    ) -> None:
        if max_input_chars <= 0:
            raise ValueError("max_input_chars must be a positive integer.")
        self._llm = llm_provider
        self._max_input_chars = max_input_chars

    @property
    def max_input_chars(self) -> int:
        return self._max_input_chars

    async def analyze(self, extraction: ExtractionResult) -> AnalysisResult:
        """Analyse an extracted document and verify all supporting evidence."""
        plain_text = extraction.plain_text
        if not plain_text or not plain_text.strip():
            raise EmptyDocumentError(
                "Cannot analyse document because extracted text is empty."
            )

        if len(plain_text) > self._max_input_chars:
            raise DocumentTooLargeError(
                f"Document length ({len(plain_text):,} chars) exceeds the "
                f"supported analysis limit ({self._max_input_chars:,} chars)."
            )

        warnings: list[str] = []
        if not extraction.quality_ok:
            warnings.append(
                "Document extraction reported quality errors; analysis may be incomplete."
            )
        for ext_warn in extraction.warnings:
            if ext_warn.severity in ("warning", "error"):
                warnings.append(
                    f"Extraction warning [{ext_warn.code}]: {ext_warn.message}"
                )

        user_prompt = build_analysis_user_prompt(extraction)
        response_schema = _ProposedAnalysisPayload.model_json_schema()

        try:
            raw_payload = await self._llm.generate_structured(
                system_prompt=POLICY_ANALYSIS_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                response_schema=response_schema,
            )
        except Exception as exc:
            raise ProviderFailureError(
                f"LLM provider failed during policy analysis: {exc}"
            ) from exc

        if not isinstance(raw_payload, dict):
            raise InvalidModelResponseError(
                "LLM provider returned a non-object structured response."
            )

        try:
            proposed = _ProposedAnalysisPayload.model_validate(raw_payload)
        except ValidationError as exc:
            raise InvalidModelResponseError(
                f"LLM response failed schema validation: {exc}"
            ) from exc

        warnings.extend(proposed.warnings)

        verified_findings: list[PolicyFinding] = []
        for idx, pf in enumerate(proposed.findings, start=1):
            verified_refs: list[EvidenceReference] = []
            for ev in pf.evidence:
                res = try_verify_quotation(
                    plain_text,
                    ev.quote,
                    sections=extraction.sections,
                )
                if res.verified and res.evidence is not None:
                    verified_refs.append(res.evidence)
                else:
                    warnings.append(
                        f"Rejected unverifiable quotation for finding '{pf.title}': "
                        f"{res.reason}"
                    )

            if not verified_refs:
                warnings.append(
                    f"Rejected unsupported finding '{pf.title}': "
                    "no verifiable evidence quotations."
                )
                continue

            verified_findings.append(
                PolicyFinding(
                    finding_id=f"find-{len(verified_findings) + 1:04d}",
                    category=pf.category,
                    title=pf.title,
                    summary=pf.summary,
                    disclosure_status=pf.disclosure_status,
                    practice_stance=pf.practice_stance,
                    context=pf.context.to_practice_context() if pf.context else None,
                    evidence=verified_refs,
                    uncertainty_note=pf.uncertainty_note,
                )
            )

        summary = proposed.summary
        if proposed.findings and not verified_findings:
            summary = (
                "No verified findings could be confirmed from the document because "
                "all proposed findings failed evidence verification."
            )
            warnings.append(
                "All proposed findings failed evidence verification; the "
                "uncorroborated model summary was replaced."
            )

        missing_disclosures = [
            MissingInformationDisclosure(
                category=md.category,
                topic=md.topic,
                description=md.description,
                status=md.status,
            )
            for md in proposed.missing_disclosures
        ]

        return AnalysisResult(
            document_title=extraction.title,
            summary=summary,
            findings=verified_findings,
            missing_disclosures=missing_disclosures,
            warnings=warnings,
        )


async def analyze_policy(
    extraction: ExtractionResult,
    llm_provider: LLMProvider,
    *,
    max_input_chars: int = DEFAULT_MAX_INPUT_CHARS,
) -> AnalysisResult:
    """Convenience function to run PolicyAnalysisService on an ExtractionResult."""
    service = PolicyAnalysisService(llm_provider, max_input_chars=max_input_chars)
    return await service.analyze(extraction)
