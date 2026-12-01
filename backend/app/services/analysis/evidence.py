"""Programmatic evidence validation against extracted document text.

Every quotation proposed for a policy finding must be verified as an exact
substring of the extracted ``plain_text`` before offsets or section metadata
are attached.  Unverifiable quotations are rejected rather than approximated.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from app.schemas.analysis import EvidenceReference
from app.schemas.document import DocumentSection


class EvidenceValidationError(ValueError):
    """Raised when a proposed quotation cannot be verified against the source text."""


@dataclass(frozen=True)
class EvidenceVerificationResult:
    """Non-raising outcome for callers validating batches of quotations."""

    verified: bool
    evidence: EvidenceReference | None = None
    match_count: int = 0
    reason: str | None = None


def _find_all_occurrences(plain_text: str, quote: str) -> list[int]:
    """Return all 0-based start offsets where *quote* appears in *plain_text*."""
    offsets: list[int] = []
    start = 0
    step = len(quote)
    while True:
        idx = plain_text.find(quote, start)
        if idx == -1:
            break
        offsets.append(idx)
        start = idx + step
    return offsets


def _find_matching_section(
    start_offset: int,
    end_offset: int,
    sections: Sequence[DocumentSection] | None,
) -> DocumentSection | None:
    """Associate a character span with the containing (or overlapping) DocumentSection."""
    if not sections:
        return None

    # Prefer full containment within a single section.
    for section in sections:
        if section.start_offset <= start_offset and end_offset <= section.end_offset:
            return section

    # Fall back to the first overlapping section if a quote spans a boundary.
    for section in sections:
        if section.start_offset < end_offset and start_offset < section.end_offset:
            return section

    return None


def _build_reference(
    quote: str,
    start_offset: int,
    occurrence_index: int,
    sections: Sequence[DocumentSection] | None,
) -> EvidenceReference:
    end_offset = start_offset + len(quote)
    section = _find_matching_section(start_offset, end_offset, sections)
    return EvidenceReference(
        quote=quote,
        start_offset=start_offset,
        end_offset=end_offset,
        section_id=section.section_id if section else None,
        heading=section.heading if section else None,
        page=section.page if section else None,
        occurrence_index=occurrence_index,
    )


def verify_quotation(
    plain_text: str,
    quote: str,
    *,
    sections: Sequence[DocumentSection] | None = None,
    occurrence_index: int | None = None,
    preferred_section_id: str | None = None,
) -> EvidenceReference:
    """Verify that *quote* exists verbatim in *plain_text* and compute its offsets.

    Args:
        plain_text: The full extracted document text.
        quote: Exact quotation string to verify.
        sections: Optional extracted sections used to attach section_id, heading, and page.
        occurrence_index: Optional 0-based index selecting a specific match when *quote*
            appears multiple times. Defaults to 0 unless *preferred_section_id* is given.
        preferred_section_id: Optional section_id to disambiguate repeated quotations.

    Raises:
        EvidenceValidationError: If *quote* is empty/whitespace, missing from
            *plain_text*, or the requested *occurrence_index* / *preferred_section_id*
            cannot be resolved.
    """
    if not plain_text:
        raise EvidenceValidationError("Source document text is empty.")
    if not quote or not quote.strip():
        raise EvidenceValidationError("Proposed quotation is empty or whitespace-only.")

    matches = _find_all_occurrences(plain_text, quote)
    if not matches:
        raise EvidenceValidationError("Proposed quotation was not found in source text.")

    if preferred_section_id is not None:
        if not sections:
            raise EvidenceValidationError(
                f"Cannot match preferred section '{preferred_section_id}' without sections."
            )
        candidates: list[tuple[int, int]] = []
        for idx, start in enumerate(matches):
            sec = _find_matching_section(start, start + len(quote), sections)
            if sec is not None and sec.section_id == preferred_section_id:
                candidates.append((idx, start))
        if not candidates:
            raise EvidenceValidationError(
                f"Quotation was not found in section '{preferred_section_id}'."
            )
        if occurrence_index is not None:
            for idx, start in candidates:
                if idx == occurrence_index:
                    return _build_reference(quote, start, idx, sections)
            raise EvidenceValidationError(
                f"Occurrence index {occurrence_index} is not in section '{preferred_section_id}'."
            )
        chosen_idx, chosen_start = candidates[0]
        return _build_reference(quote, chosen_start, chosen_idx, sections)

    chosen_idx = 0 if occurrence_index is None else occurrence_index
    if chosen_idx < 0 or chosen_idx >= len(matches):
        raise EvidenceValidationError(
            f"Occurrence index {chosen_idx} out of range for {len(matches)} match(es)."
        )

    return _build_reference(quote, matches[chosen_idx], chosen_idx, sections)


def find_all_evidence(
    plain_text: str,
    quote: str,
    *,
    sections: Sequence[DocumentSection] | None = None,
) -> list[EvidenceReference]:
    """Return an EvidenceReference for every exact occurrence of *quote* in *plain_text*."""
    if not plain_text or not quote or not quote.strip():
        return []

    matches = _find_all_occurrences(plain_text, quote)
    return [
        _build_reference(quote, start, idx, sections)
        for idx, start in enumerate(matches)
    ]


def try_verify_quotation(
    plain_text: str,
    quote: str,
    *,
    sections: Sequence[DocumentSection] | None = None,
    occurrence_index: int | None = None,
    preferred_section_id: str | None = None,
) -> EvidenceVerificationResult:
    """Non-raising wrapper around :func:`verify_quotation`."""
    matches = _find_all_occurrences(plain_text, quote) if (plain_text and quote) else []
    try:
        evidence = verify_quotation(
            plain_text,
            quote,
            sections=sections,
            occurrence_index=occurrence_index,
            preferred_section_id=preferred_section_id,
        )
        return EvidenceVerificationResult(
            verified=True,
            evidence=evidence,
            match_count=len(matches),
        )
    except EvidenceValidationError as exc:
        return EvidenceVerificationResult(
            verified=False,
            evidence=None,
            match_count=len(matches),
            reason=str(exc),
        )
