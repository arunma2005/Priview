"""Evidence revalidation for client-submitted AnalysisResult payloads (M3.3).

Prevents tampering or fabricated evidence from influencing deterministic scores
by revalidating every submitted quotation and offset against ``source_text``
via M2's :func:`app.services.analysis.evidence.try_verify_quotation`.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.schemas.analysis import AnalysisResult, EvidenceReference, PolicyFinding
from app.schemas.document import DocumentSection
from app.services.analysis.evidence import try_verify_quotation


def _filter_verified_sections(
    source_text: str,
    sections: Sequence[DocumentSection] | None,
) -> list[DocumentSection] | None:
    """Keep only client-supplied sections whose bounds and slice match *source_text*."""
    if not sections:
        return None

    text_len = len(source_text)
    verified: list[DocumentSection] = []
    for sec in sections:
        if sec.start_offset < 0 or sec.end_offset <= sec.start_offset or sec.end_offset > text_len:
            continue
        expected = f"{sec.heading}\n\n{sec.text}" if sec.heading else sec.text
        if source_text[sec.start_offset : sec.end_offset] == expected:
            verified.append(sec)
    return verified or None


def revalidate_analysis_evidence(
    analysis: AnalysisResult,
    source_text: str,
    *,
    sections: Sequence[DocumentSection] | None = None,
) -> tuple[AnalysisResult, list[str]]:
    """Revalidate all findings' quotations and offsets against *source_text*.

    Returns a sanitized ``AnalysisResult`` containing only findings backed by at
    least one revalidated ``EvidenceReference``, plus human-readable warnings
    for any rejected quotations or findings.
    """
    verified_sections = _filter_verified_sections(source_text, sections)
    warnings: list[str] = []
    verified_findings: list[PolicyFinding] = []

    if sections and verified_sections is None:
        warnings.append(
            "Submitted document sections did not match source_text; "
            "section and page metadata could not be verified."
        )

    for finding in analysis.findings:
        valid_refs: list[EvidenceReference] = []
        for ev in finding.evidence:
            # 1. Verify submitted offsets match source_text exactly.
            if (
                ev.start_offset < 0
                or ev.end_offset > len(source_text)
                or source_text[ev.start_offset : ev.end_offset] != ev.quote
            ):
                warnings.append(
                    f"Rejected evidence for finding '{finding.title}': "
                    "submitted offsets do not match source text."
                )
                continue

            # 2. Reverify via M2's canonical verifier (preserving verified section/page
            #    metadata when valid sections were supplied).
            res = try_verify_quotation(
                source_text,
                ev.quote,
                sections=verified_sections,
                occurrence_index=ev.occurrence_index,
            )
            if (
                not res.verified
                or res.evidence is None
                or res.evidence.start_offset != ev.start_offset
                or res.evidence.end_offset != ev.end_offset
            ):
                reason = res.reason or "evidence location mismatch."
                warnings.append(
                    f"Rejected evidence for finding '{finding.title}': {reason}"
                )
                continue

            valid_refs.append(res.evidence)

        if not valid_refs:
            warnings.append(
                f"Excluded finding '{finding.title}' from scoring: "
                "no verified evidence quotations against source text."
            )
            continue

        verified_findings.append(
            finding.model_copy(update={"evidence": valid_refs})
        )

    sanitized = analysis.model_copy(
        update={
            "findings": verified_findings,
            "warnings": [*analysis.warnings, *warnings],
        }
    )
    return sanitized, warnings
