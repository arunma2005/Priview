"""Document submission and extraction API endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, UploadFile, status

from app.core.config import get_settings
from app.schemas.document import (
    SUPPORTED_EXTENSIONS,
    ExtractionResponse,
    ExtractionResult,
    SubmitTextRequest,
)
from app.services.extraction.dispatcher import extract_from_bytes, extract_from_paste

router = APIRouter(prefix="/documents", tags=["documents"])

_UPLOAD_CHUNK_SIZE = 64 * 1024  # 64 KB


def _format_limit(max_bytes: int) -> str:
    if max_bytes >= 1024 * 1024 and max_bytes % (1024 * 1024) == 0:
        return f"{max_bytes // (1024 * 1024)} MB"
    return f"{max_bytes:,} bytes"


async def _read_bounded_upload(file: UploadFile, max_bytes: int) -> bytes:
    """Read an uploaded file in chunks and abort early if it exceeds max_bytes."""
    if file.size is not None and file.size > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File size {file.size:,} bytes exceeds the {_format_limit(max_bytes)} limit.",
        )

    buffer = bytearray()
    while True:
        chunk = await file.read(_UPLOAD_CHUNK_SIZE)
        if not chunk:
            break
        if len(buffer) + len(chunk) > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"File size exceeds the {_format_limit(max_bytes)} limit.",
            )
        buffer.extend(chunk)

    return bytes(buffer)


async def extract_uploaded_document(
    file: UploadFile,
    *,
    title: str | None = None,
) -> ExtractionResult:
    """Validate an uploaded file, enforce size limits, and run text extraction."""
    filename = file.filename or ""
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in SUPPORTED_EXTENSIONS:
        await file.close()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Unsupported file extension '{ext}'. "
                f"Allowed: {', '.join(sorted(SUPPORTED_EXTENSIONS))}."
            ),
        )

    max_bytes = get_settings().max_upload_bytes
    try:
        data = await _read_bounded_upload(file, max_bytes)
    finally:
        await file.close()

    if len(data) == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Uploaded file is empty.",
        )

    mime_type = file.content_type or ""
    return extract_from_bytes(
        data,
        mime_type=mime_type,
        filename=filename,
        title=title,
    )


@router.post(
    "/upload",
    response_model=ExtractionResponse,
    summary="Upload a document (PDF, DOCX, TXT) and extract its text",
    status_code=status.HTTP_200_OK,
)
async def upload_document(
    file: UploadFile,
    title: Annotated[str | None, Form(max_length=200)] = None,
) -> ExtractionResponse:
    """Accept a file upload, validate it, and return structured extraction output."""
    result = await extract_uploaded_document(file, title=title)
    return ExtractionResponse(extraction=result)


@router.post(
    "/paste",
    response_model=ExtractionResponse,
    summary="Submit pasted policy text directly",
    status_code=status.HTTP_200_OK,
)
def paste_document(body: SubmitTextRequest) -> ExtractionResponse:
    """Accept pasted text and return structured extraction output."""
    result = extract_from_paste(body.text, title=body.title)
    return ExtractionResponse(extraction=result)
