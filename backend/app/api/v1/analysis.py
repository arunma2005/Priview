"""Policy analysis API endpoints integrating document extraction and LLM analysis."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile, status

from app.api.v1.documents import extract_uploaded_document
from app.core.config import Settings, get_settings
from app.schemas.analysis import (
    AnalyzeExtractionRequest,
    PolicyAnalysisResponse,
)
from app.schemas.document import ExtractionResult, SubmitTextRequest
from app.services.ai.factory import get_llm_provider
from app.services.ai.gemini import AIConfigurationError, AIProviderError
from app.services.analysis.analyzer import (
    DocumentTooLargeError,
    EmptyDocumentError,
    InvalidModelResponseError,
    PolicyAnalysisService,
    ProviderFailureError,
)
from app.services.extraction.dispatcher import extract_from_paste

router = APIRouter(prefix="/analysis", tags=["analysis"])


def get_analysis_service(
    settings: Annotated[Settings, Depends(get_settings)],
) -> PolicyAnalysisService:
    """Resolve the configured PolicyAnalysisService for request handling."""
    try:
        provider = get_llm_provider(settings)
    except AIConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    return PolicyAnalysisService(
        provider,
        max_input_chars=settings.analysis_max_input_chars,
    )


async def _run_analysis(
    extraction: ExtractionResult,
    service: PolicyAnalysisService,
) -> PolicyAnalysisResponse:
    """Run PolicyAnalysisService and map domain errors to clean HTTP responses."""
    try:
        analysis = await service.analyze(extraction)
    except EmptyDocumentError as exc:
        detail = str(exc)
        if extraction.warnings:
            first_warn = extraction.warnings[0].message
            detail = f"{detail} ({first_warn})"
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=detail,
        ) from exc
    except DocumentTooLargeError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=str(exc),
        ) from exc
    except InvalidModelResponseError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI provider returned an invalid analysis structure.",
        ) from exc
    except (ProviderFailureError, AIProviderError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"AI analysis provider error: {exc}",
        ) from exc

    return PolicyAnalysisResponse(extraction=extraction, analysis=analysis)


@router.post(
    "/upload",
    response_model=PolicyAnalysisResponse,
    summary="Upload a document (PDF, DOCX, TXT) and run evidence-backed policy analysis",
    status_code=status.HTTP_200_OK,
)
async def upload_and_analyze_document(
    file: UploadFile,
    service: Annotated[PolicyAnalysisService, Depends(get_analysis_service)],
    title: Annotated[str | None, Form(max_length=200)] = None,
) -> PolicyAnalysisResponse:
    """Extract an uploaded document and return verified privacy policy analysis."""
    extraction = await extract_uploaded_document(file, title=title)
    return await _run_analysis(extraction, service)


@router.post(
    "/paste",
    response_model=PolicyAnalysisResponse,
    summary="Submit pasted policy text and run evidence-backed policy analysis",
    status_code=status.HTTP_200_OK,
)
async def paste_and_analyze_document(
    body: SubmitTextRequest,
    service: Annotated[PolicyAnalysisService, Depends(get_analysis_service)],
) -> PolicyAnalysisResponse:
    """Extract pasted policy text and return verified privacy policy analysis."""
    extraction = extract_from_paste(body.text, title=body.title)
    return await _run_analysis(extraction, service)


@router.post(
    "/analyze",
    response_model=PolicyAnalysisResponse,
    summary="Analyse an already-extracted policy document payload",
    status_code=status.HTTP_200_OK,
)
async def analyze_extracted_document(
    body: AnalyzeExtractionRequest,
    service: Annotated[PolicyAnalysisService, Depends(get_analysis_service)],
) -> PolicyAnalysisResponse:
    """Run evidence-backed analysis on an existing ExtractionResult."""
    return await _run_analysis(body.extraction, service)
