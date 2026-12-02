"""Authenticated case, document, and deadline routes."""

from __future__ import annotations

import logging
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile
from sqlalchemy.orm import Session

from server.config import get_settings
from server.db import get_db
from server.errors import AppError, DocumentError, RateLimitError
from server.jobs import create_job, enqueue_job
from server.models import (
    CaseDetailResponse,
    CaseListResponse,
    CaseTextRequest,
    CaseUpdateRequest,
    DeadlineUpdateRequest,
    DeleteResponse,
)
from server.routers.deps import require_user
from server.services.cases import (
    create_case_from_pdf,
    create_case_from_text,
    delete_case,
    delete_document,
    get_case_detail,
    get_document_for_download,
    list_cases,
    update_case,
    update_deadline,
)
from server.services.document_parser import sanitize_filename
from server.services.ratelimit import client_identifier, get_rate_limiter

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/cases", tags=["cases"])
deadlines_router = APIRouter(prefix="/api/deadlines", tags=["cases"])

_ALLOWED_PDF_TYPES = {
    "application/pdf",
    "application/x-pdf",
    "application/octet-stream",
    "binary/octet-stream",
}


def _enforce(request: Request, user_id: str, category: str, limit: int) -> None:
    settings = get_settings()
    key = f"{category}:{user_id}:{client_identifier(request)}"
    result = get_rate_limiter().check(key, limit, settings.rate_limit_window_seconds)
    if not result.allowed:
        raise RateLimitError(result.retry_after)


@router.get("", response_model=CaseListResponse)
def index(
    user=Depends(require_user),
    db: Session = Depends(get_db),
) -> CaseListResponse:
    return CaseListResponse(cases=list_cases(db, user))


@router.post("/text", response_model=CaseDetailResponse, status_code=201)
def create_from_text(
    payload: CaseTextRequest,
    request: Request,
    user=Depends(require_user),
    db: Session = Depends(get_db),
) -> CaseDetailResponse:
    _enforce(request, user.id, "cases", 60)
    case = create_case_from_text(
        db,
        user,
        text=payload.text,
        language=payload.language,
        source_name=payload.source_name,
        request=request,
    )
    return CaseDetailResponse(**get_case_detail(db, user, case.id))


@router.post("/upload", response_model=CaseDetailResponse, status_code=201)
async def create_from_pdf(
    request: Request,
    file: UploadFile = File(...),
    language: str = Form(default="en"),
    user=Depends(require_user),
    db: Session = Depends(get_db),
) -> CaseDetailResponse:
    settings = get_settings()
    _enforce(request, user.id, "cases", 60)

    code = (language or "en").strip().lower()
    if code not in {"en", "hi", "mr", "gu", "ta", "te", "bn"}:
        raise AppError(
            "unsupported_language",
            "That language is not available yet.",
            hint="Choose English, Hindi, Marathi, Gujarati, Tamil, Telugu, or Bengali.",
            status_code=422,
        )

    display_name = sanitize_filename(file.filename)
    content_type = (file.content_type or "").split(";")[0].strip().lower()
    if content_type and content_type not in _ALLOWED_PDF_TYPES:
        raise DocumentError(
            "unsupported_file",
            "That file type is not supported for upload.",
            hint="Upload a PDF, or paste the notice text instead.",
        )

    try:
        data = await file.read(settings.max_upload_bytes + 1)
    except Exception as exc:
        raise DocumentError(
            "upload_read_failed",
            "We could not read that upload.",
            hint="Try again, or paste the notice text instead.",
        ) from exc
    finally:
        try:
            await file.close()
        except Exception:  # pragma: no cover - defensive cleanup
            pass

    if len(data) > settings.max_upload_bytes:
        raise DocumentError(
            "pdf_too_large",
            f"That PDF is larger than {settings.max_upload_mb} MB.",
            hint="Upload a smaller PDF, or paste only the notice text.",
            status_code=413,
        )

    case, document, ocr_queued = create_case_from_pdf(
        db,
        user,
        data=data,
        filename=display_name,
        language=code,
        request=request,
    )

    if ocr_queued:
        job = create_job(db, user_id=user.id, kind="ocr")
        queued = await enqueue_job(job.id, "ocr_document", document_id=document.id)
        if not queued:
            job.status = "failed"
            job.error = (
                "The background reader is not running. Paste the notice text "
                "instead, or ask the operator to start the worker."
            )
            document.status = "failed"
            document.error = job.error
            case.status = "failed"
            db.commit()
            logger.warning("OCR for document %s could not be queued", document.id)

    return CaseDetailResponse(**get_case_detail(db, user, case.id))


@router.get("/{case_id}", response_model=CaseDetailResponse)
def detail(
    case_id: str,
    user=Depends(require_user),
    db: Session = Depends(get_db),
) -> CaseDetailResponse:
    return CaseDetailResponse(**get_case_detail(db, user, case_id))


@router.patch("/{case_id}", response_model=CaseDetailResponse)
def edit(
    case_id: str,
    payload: CaseUpdateRequest,
    request: Request,
    user=Depends(require_user),
    db: Session = Depends(get_db),
) -> CaseDetailResponse:
    return CaseDetailResponse(
        **update_case(
            db,
            user,
            case_id,
            title=payload.title,
            status=payload.status,
            request=request,
        )
    )


@router.delete("/{case_id}", response_model=DeleteResponse)
def remove(
    case_id: str,
    request: Request,
    user=Depends(require_user),
    db: Session = Depends(get_db),
) -> DeleteResponse:
    purge_after = delete_case(db, user, case_id, request)
    return DeleteResponse(
        purge_after=purge_after,
        message=(
            "This case is scheduled for deletion. Sign in and contact support "
            "within the grace period to restore it."
        ),
    )


@router.get("/{case_id}/documents/{document_id}/download")
def download(
    case_id: str,
    document_id: str,
    user=Depends(require_user),
    db: Session = Depends(get_db),
) -> Response:
    document, payload = get_document_for_download(db, user, case_id, document_id)
    from server.security import decrypt_text

    filename = decrypt_text(document.filename_enc) or "notice"
    ascii_name = filename.encode("ascii", "ignore").decode("ascii") or "notice"
    headers = {
        "Content-Disposition": (
            f"attachment; filename=\"{ascii_name}\"; "
            f"filename*=UTF-8''{quote(filename)}"
        ),
        "Cache-Control": "no-store",
    }
    return Response(
        content=payload,
        media_type=document.mime_type or "application/octet-stream",
        headers=headers,
    )


@router.delete("/{case_id}/documents/{document_id}", response_model=DeleteResponse)
def remove_document(
    case_id: str,
    document_id: str,
    request: Request,
    user=Depends(require_user),
    db: Session = Depends(get_db),
) -> DeleteResponse:
    purge_after = delete_document(db, user, case_id, document_id, request)
    return DeleteResponse(
        purge_after=purge_after,
        message="This document is scheduled for deletion.",
    )


@deadlines_router.patch("/{deadline_id}")
def edit_deadline(
    deadline_id: str,
    payload: DeadlineUpdateRequest,
    request: Request,
    user=Depends(require_user),
    db: Session = Depends(get_db),
) -> dict:
    return update_deadline(
        db, user, deadline_id, status=payload.status, request=request
    )
