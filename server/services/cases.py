"""Cases, documents, deadlines, and their audit trail.

A case is the durable version of one notice. It stores:
- the full analysis (encrypted),
- the original document (encrypted in the object store, or encrypted text),
- every deadline as a separate row so reminders can target them,
- an append-only audit trail.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from server.config import get_settings
from server.db_models import Case, Deadline, Document, Reminder, User, utcnow
from server.errors import AppError, DocumentError
from server.security import (
    decrypt_text,
    encrypt_text,
    stable_object_key,
)
from server.services.audit import write_audit
from server.services.document_parser import parse_pdf_bytes, sanitize_filename
from server.services.object_store import get_object_store
from server.services.simplifier import analyze_notice

logger = logging.getLogger(__name__)


def _analysis_dict(case: Case) -> dict[str, Any] | None:
    raw = decrypt_text(case.analysis_enc)
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(value, dict) or value.get("status") == "processing":
        return None
    return value


def _title_for(analysis) -> str:  # noqa: ANN001 - AnalysisResponse
    # Keep the title language-independent: the notice label is already localised.
    return analysis.notice_type_label[:120]


def _next_deadline(deadlines: list[Deadline]) -> date | None:
    upcoming = [d.due_date for d in deadlines if d.status == "pending"]
    return min(upcoming) if upcoming else None


def _store_analysis(
    db: Session,
    *,
    user: User,
    analysis,  # noqa: ANN001 - AnalysisResponse
    title: str,
    request: Request | None,
    source_kind: str,
) -> Case:
    case = Case(
        user_id=user.id,
        title_enc=encrypt_text(title),
        notice_type=analysis.notice_type,
        language=analysis.language,
        status="open",
        analysis_enc=encrypt_text(analysis.model_dump_json()),
    )
    db.add(case)
    db.flush()

    deadlines: list[Deadline] = []
    for item in analysis.deadlines:
        try:
            due = date.fromisoformat(item.date)
        except ValueError:
            continue
        deadline = Deadline(
            case_id=case.id,
            user_id=user.id,
            label=item.label,
            due_date=due,
            source=item.source,
            severity=item.severity,
            status="pending",
            note=item.note,
        )
        db.add(deadline)
        deadlines.append(deadline)
    case.next_deadline = _next_deadline(deadlines)

    write_audit(
        db,
        action="case.created",
        entity_type="case",
        user_id=user.id,
        entity_id=case.id,
        request=request,
        meta={
            "notice_type": analysis.notice_type,
            "language": analysis.language,
            "source": source_kind,
            "deadlines": len(deadlines),
        },
    )
    db.commit()
    db.refresh(case)
    return case


def create_case_from_text(
    db: Session,
    user: User,
    *,
    text: str,
    language: str,
    source_name: str,
    request: Request | None,
) -> Case:
    analysis = analyze_notice(
        text=text,
        language=language,
        source_name=sanitize_filename(source_name),
        source_kind="text",
    )
    case = _store_analysis(
        db,
        user=user,
        analysis=analysis,
        title=_title_for(analysis),
        request=request,
        source_kind="text",
    )
    document = Document(
        case_id=case.id,
        user_id=user.id,
        filename_enc=encrypt_text(sanitize_filename(source_name)),
        mime_type="text/plain",
        size_bytes=len(text.encode("utf-8")),
        sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        storage_key=None,
        is_encrypted=True,
        page_count=None,
        status="extracted",
        extracted_text_enc=encrypt_text(text),
    )
    db.add(document)
    write_audit(
        db,
        action="document.added",
        entity_type="document",
        user_id=user.id,
        entity_id=document.id,
        request=request,
        meta={"kind": "text", "bytes": document.size_bytes},
    )
    db.commit()
    return case


def _placeholder_analysis(language: str) -> str:
    return encrypt_text(json.dumps({"status": "processing", "language": language}))


def create_case_from_pdf(
    db: Session,
    user: User,
    *,
    data: bytes,
    filename: str,
    language: str,
    request: Request | None,
) -> tuple[Case, Document, bool]:
    """Store a PDF and analyse it. Returns (case, document, ocr_queued)."""
    settings = get_settings()
    display_name = sanitize_filename(filename)
    if len(data) > settings.max_upload_bytes:
        raise DocumentError(
            "pdf_too_large",
            f"That PDF is larger than {settings.max_upload_mb} MB.",
            hint="Upload a smaller PDF, or paste only the notice text.",
        )
    if b"%PDF-" not in data[:1024]:
        raise DocumentError(
            "not_pdf",
            "That file does not look like a PDF.",
            hint="Upload a PDF file, or paste the notice text in the text tab.",
        )

    scanned = False
    text = ""
    pages = 0
    try:
        parsed = parse_pdf_bytes(data, display_name)
        text = parsed.text
        pages = parsed.pages
    except DocumentError as exc:
        if exc.code != "pdf_scanned":
            raise
        scanned = True
        text = ""

    storage_key = stable_object_key(f"users/{user.id}/documents", ".pdf")
    get_object_store().put(storage_key, data, "application/pdf")

    if scanned or len(text.strip()) < 30:
        # Create the case immediately so the citizen can see it is being read.
        case = Case(
            user_id=user.id,
            title_enc=encrypt_text(display_name[:120] or "Scanned legal notice"),
            notice_type="generic",
            language=language,
            status="open",
            analysis_enc=_placeholder_analysis(language),
        )
        db.add(case)
        db.flush()
        document = Document(
            case_id=case.id,
            user_id=user.id,
            filename_enc=encrypt_text(display_name),
            mime_type="application/pdf",
            size_bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            storage_key=storage_key,
            is_encrypted=True,
            page_count=pages or None,
            status="ocr_queued",
        )
        db.add(document)
        write_audit(
            db,
            action="case.created",
            entity_type="case",
            user_id=user.id,
            entity_id=case.id,
            request=request,
            meta={"notice_type": "generic", "source": "pdf", "ocr_queued": True},
        )
        write_audit(
            db,
            action="document.added",
            entity_type="document",
            user_id=user.id,
            entity_id=document.id,
            request=request,
            meta={"kind": "pdf", "bytes": len(data), "ocr_queued": True},
        )
        db.commit()
        db.refresh(case)
        db.refresh(document)
        return case, document, True

    analysis = analyze_notice(
        text=text,
        language=language,
        source_name=display_name,
        source_kind="pdf",
        pages=pages,
    )
    case = _store_analysis(
        db,
        user=user,
        analysis=analysis,
        title=_title_for(analysis),
        request=request,
        source_kind="pdf",
    )
    document = Document(
        case_id=case.id,
        user_id=user.id,
        filename_enc=encrypt_text(display_name),
        mime_type="application/pdf",
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        storage_key=storage_key,
        is_encrypted=True,
        page_count=pages,
        status="extracted",
        extracted_text_enc=encrypt_text(text),
    )
    db.add(document)
    write_audit(
        db,
        action="document.added",
        entity_type="document",
        user_id=user.id,
        entity_id=document.id,
        request=request,
        meta={"kind": "pdf", "bytes": len(data), "pages": pages},
    )
    db.commit()
    return case, document, False


def get_case_or_404(db: Session, user: User, case_id: str) -> Case:
    case = db.scalars(
        select(Case).where(
            Case.id == case_id,
            Case.user_id == user.id,
            Case.deleted_at.is_(None),
        )
    ).first()
    if case is None:
        raise AppError(
            "case_not_found",
            "That case could not be found.",
            hint="Open My Cases and choose a case from the list.",
            status_code=404,
        )
    return case


def _document_payload(document: Document) -> dict[str, Any]:
    return {
        "id": document.id,
        "filename": decrypt_text(document.filename_enc),
        "mime_type": document.mime_type,
        "size_bytes": document.size_bytes,
        "status": document.status,
        "page_count": document.page_count,
        "created_at": document.created_at.isoformat(),
        "error": document.error,
    }


def _deadline_payload(deadline: Deadline) -> dict[str, Any]:
    today = datetime.now(ZoneInfo(get_settings().timezone)).date()
    return {
        "id": deadline.id,
        "label": deadline.label,
        "due_date": deadline.due_date.isoformat(),
        "days_remaining": (deadline.due_date - today).days,
        "source": deadline.source,
        "severity": deadline.severity,
        "status": deadline.status,
        "note": deadline.note,
    }


def list_cases(db: Session, user: User, limit: int = 50) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(Case)
        .where(Case.user_id == user.id, Case.deleted_at.is_(None))
        .order_by(Case.updated_at.desc())
        .limit(max(1, min(limit, 100)))
    ).all()
    result: list[dict[str, Any]] = []
    for case in rows:
        analysis = _analysis_dict(case)
        preview = ""
        if analysis:
            preview = str(analysis.get("summary_body", ""))[:180]
        result.append(
            {
                "id": case.id,
                "title": decrypt_text(case.title_enc),
                "notice_type": case.notice_type,
                "language": case.language,
                "status": case.status,
                "next_deadline": case.next_deadline.isoformat()
                if case.next_deadline
                else None,
                "preview": preview,
                "created_at": case.created_at.isoformat(),
                "updated_at": case.updated_at.isoformat(),
                "processing": analysis is None and case.status == "open",
            }
        )
    return result


def get_case_detail(db: Session, user: User, case_id: str) -> dict[str, Any]:
    case = get_case_or_404(db, user, case_id)
    documents = db.scalars(
        select(Document)
        .where(Document.case_id == case.id, Document.deleted_at.is_(None))
        .order_by(Document.created_at.desc())
    ).all()
    deadlines = db.scalars(
        select(Deadline)
        .where(Deadline.case_id == case.id, Deadline.deleted_at.is_(None))
        .order_by(Deadline.due_date.asc())
    ).all()
    reminders = db.scalars(
        select(Reminder)
        .where(Reminder.user_id == user.id, Reminder.deadline_id.in_([d.id for d in deadlines]))
        .order_by(Reminder.created_at.desc())
        .limit(50)
    ).all() if deadlines else []

    return {
        "id": case.id,
        "title": decrypt_text(case.title_enc),
        "notice_type": case.notice_type,
        "language": case.language,
        "status": case.status,
        "next_deadline": case.next_deadline.isoformat() if case.next_deadline else None,
        "created_at": case.created_at.isoformat(),
        "updated_at": case.updated_at.isoformat(),
        "analysis": _analysis_dict(case),
        "documents": [_document_payload(document) for document in documents],
        "deadlines": [_deadline_payload(deadline) for deadline in deadlines],
        "reminders": [
            {
                "id": reminder.id,
                "deadline_id": reminder.deadline_id,
                "offset_days": reminder.offset_days,
                "channel": reminder.channel,
                "status": reminder.status,
                "sent_at": reminder.sent_at.isoformat() if reminder.sent_at else None,
            }
            for reminder in reminders
        ],
    }


def update_case(
    db: Session,
    user: User,
    case_id: str,
    *,
    title: str | None,
    status: str | None,
    request: Request | None,
) -> dict[str, Any]:
    case = get_case_or_404(db, user, case_id)
    if title:
        case.title_enc = encrypt_text(title.strip()[:120])
    if status:
        if status not in {"open", "closed", "archived"}:
            raise AppError(
                "invalid_status",
                "That case status is not available.",
                hint="Choose open, closed, or archived.",
                status_code=422,
            )
        case.status = status
        case.closed_at = utcnow() if status == "closed" else None
    case.updated_at = utcnow()
    write_audit(
        db,
        action="case.updated",
        entity_type="case",
        user_id=user.id,
        entity_id=case.id,
        request=request,
        meta={"status": status, "title_changed": bool(title)},
    )
    db.commit()
    return get_case_detail(db, user, case_id)


def delete_case(db: Session, user: User, case_id: str, request: Request | None) -> str:
    case = get_case_or_404(db, user, case_id)
    settings = get_settings()
    now = utcnow()
    purge_after = now + timedelta(days=settings.deletion_grace_days)
    case.deleted_at = now
    case.purge_after = purge_after
    for document in db.scalars(
        select(Document).where(Document.case_id == case.id, Document.deleted_at.is_(None))
    ).all():
        document.deleted_at = now
        document.purge_after = purge_after
    write_audit(
        db,
        action="case.delete_requested",
        entity_type="case",
        user_id=user.id,
        entity_id=case.id,
        request=request,
        meta={"purge_after": purge_after.isoformat()},
    )
    db.commit()
    return purge_after.isoformat()


def get_document_for_download(
    db: Session, user: User, case_id: str, document_id: str
) -> tuple[Document, bytes]:
    case = get_case_or_404(db, user, case_id)
    document = db.scalars(
        select(Document).where(
            Document.id == document_id,
            Document.case_id == case.id,
            Document.user_id == user.id,
            Document.deleted_at.is_(None),
        )
    ).first()
    if document is None:
        raise AppError(
            "document_not_found",
            "That document could not be found.",
            hint="Open My Cases and try again.",
            status_code=404,
        )
    if document.storage_key:
        payload = get_object_store().get(document.storage_key)
    else:
        payload = decrypt_text(document.extracted_text_enc).encode("utf-8")
    return document, payload


def delete_document(
    db: Session, user: User, case_id: str, document_id: str, request: Request | None
) -> str:
    case = get_case_or_404(db, user, case_id)
    document = db.scalars(
        select(Document).where(
            Document.id == document_id,
            Document.case_id == case.id,
            Document.user_id == user.id,
            Document.deleted_at.is_(None),
        )
    ).first()
    if document is None:
        raise AppError(
            "document_not_found",
            "That document could not be found.",
            hint="Open My Cases and try again.",
            status_code=404,
        )
    settings = get_settings()
    now = utcnow()
    purge_after = now + timedelta(days=settings.deletion_grace_days)
    document.deleted_at = now
    document.purge_after = purge_after
    write_audit(
        db,
        action="document.delete_requested",
        entity_type="document",
        user_id=user.id,
        entity_id=document.id,
        request=request,
        meta={"purge_after": purge_after.isoformat()},
    )
    db.commit()
    return purge_after.isoformat()


def update_deadline(
    db: Session,
    user: User,
    deadline_id: str,
    *,
    status: str,
    request: Request | None,
) -> dict[str, Any]:
    if status not in {"pending", "done", "dismissed"}:
        raise AppError(
            "invalid_status",
            "That deadline status is not available.",
            hint="Choose pending, done, or dismissed.",
            status_code=422,
        )
    deadline = db.scalars(
        select(Deadline).where(
            Deadline.id == deadline_id,
            Deadline.user_id == user.id,
            Deadline.deleted_at.is_(None),
        )
    ).first()
    if deadline is None:
        raise AppError(
            "deadline_not_found",
            "That deadline could not be found.",
            hint="Refresh the case and try again.",
            status_code=404,
        )
    deadline.status = status
    deadline.updated_at = utcnow()
    case = db.get(Case, deadline.case_id)
    if case is not None:
        siblings = db.scalars(
            select(Deadline).where(
                Deadline.case_id == case.id, Deadline.deleted_at.is_(None)
            )
        ).all()
        case.next_deadline = _next_deadline(siblings)
    write_audit(
        db,
        action="deadline.updated",
        entity_type="deadline",
        user_id=user.id,
        entity_id=deadline.id,
        request=request,
        meta={"status": status},
    )
    db.commit()
    return _deadline_payload(deadline)
