"""Background worker (arq).

Start it in a second terminal:

    ./venv/bin/arq server.worker.WorkerSettings

It handles:
- ``ocr_document``: read a scanned PDF, extract text, and re-run the analysis,
- ``generate_tts``: create an audio file and store it encrypted,
- ``send_reminders_job``: every 15 minutes, send due deadline reminders,
- ``purge_deleted_job``: daily, hard-delete data past its retention period.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date

from arq import cron
from arq.connections import RedisSettings
from sqlalchemy import delete

from server.config import get_settings
from server.db import SessionLocal, engine, init_db
from server.db_models import BackgroundJob, Case, Deadline, Document, User, utcnow
from server.security import decrypt_text, encrypt_text, stable_object_key
from server.services.audit import write_audit
from server.services.object_store import get_object_store
from server.services.ocr import OCRUnavailable, ocr_pdf_bytes
from server.services.purge import purge_expired
from server.services.reminders import send_due_reminders
from server.services.sarvam_service import get_sarvam_service
from server.services.simplifier import analyze_notice

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("nyayadost.worker")


def _set_job(
    db,
    job_id: str | None,
    *,
    status: str,
    result: dict | None = None,
    error: str | None = None,
) -> None:
    if not job_id:
        return
    job = db.get(BackgroundJob, job_id)
    if job is not None:
        job.status = status
        job.result = result
        job.error = error
        job.updated_at = utcnow()


def _process_ocr(job_id: str, document_id: str) -> None:
    db = SessionLocal()
    document = None
    try:
        document = db.get(Document, document_id)
        if document is None or document.deleted_at is not None or not document.storage_key:
            _set_job(db, job_id, status="failed", error="Document is no longer available")
            db.commit()
            return
        case = db.get(Case, document.case_id)
        if case is None or case.deleted_at is not None:
            _set_job(db, job_id, status="failed", error="Case is no longer available")
            db.commit()
            return

        _set_job(db, job_id, status="running")
        db.commit()

        payload = get_object_store().get(document.storage_key)
        text, pages, warnings = ocr_pdf_bytes(payload, case.language)
        if len(text.strip()) < 30:
            document.status = "failed"
            document.error = (
                "We could not read enough text from this scan. Paste the text manually."
            )
            case.status = "failed"
            case.updated_at = utcnow()
            _set_job(
                db,
                job_id,
                status="failed",
                error="Not enough readable text in the scan",
            )
            db.commit()
            return

        document.extracted_text_enc = encrypt_text(text)
        document.status = "extracted"
        document.page_count = pages
        document.error = None

        analysis = analyze_notice(
            text=text,
            language=case.language,
            source_name=decrypt_text(document.filename_enc),
            source_kind="pdf",
            pages=pages,
            warnings=warnings,
        )
        case.notice_type = analysis.notice_type
        case.title_enc = encrypt_text(analysis.notice_type_label[:120])
        case.analysis_enc = encrypt_text(analysis.model_dump_json())
        case.updated_at = utcnow()

        # Replace the deadline rows with the ones from the new analysis.
        db.execute(delete(Deadline).where(Deadline.case_id == case.id))
        due_dates: list[date] = []
        for item in analysis.deadlines:
            try:
                due = date.fromisoformat(item.date)
            except ValueError:
                continue
            db.add(
                Deadline(
                    case_id=case.id,
                    user_id=case.user_id,
                    label=item.label,
                    due_date=due,
                    source=item.source,
                    severity=item.severity,
                    status="pending",
                    note=item.note,
                )
            )
            due_dates.append(due)
        case.next_deadline = min(due_dates) if due_dates else None

        write_audit(
            db,
            action="document.ocr_completed",
            entity_type="document",
            user_id=case.user_id,
            entity_id=document.id,
            actor_type="system",
            meta={
                "pages": pages,
                "notice_type": analysis.notice_type,
                "warnings": len(warnings),
            },
        )
        _set_job(
            db,
            job_id,
            status="done",
            result={
                "document_id": document.id,
                "case_id": case.id,
                "notice_type": analysis.notice_type,
                "pages": pages,
            },
        )
        db.commit()
        logger.info("OCR finished for document %s", document.id)
    except Exception as exc:
        logger.exception("OCR job %s failed", job_id)
        db.rollback()
        failed_case = db.get(Case, document.case_id) if document is not None else None
        if failed_case is not None:
            failed_case.status = "failed"
            failed_case.updated_at = utcnow()
        _set_job(db, job_id, status="failed", error="OCR failed")
        db.commit()
    finally:
        db.close()


def _process_tts(job_id: str, user_id: str, text: str, language: str, speaker: str | None) -> None:
    db = SessionLocal()
    try:
        _set_job(db, job_id, status="running")
        db.commit()
        result = get_sarvam_service().text_to_speech(text, language, speaker, 1.0)
        suffix = ".mp3" if "mpeg" in result.mime_type else ".wav"
        key = stable_object_key(f"users/{user_id}/audio", suffix)
        get_object_store().put(key, result.audio, result.mime_type)
        _set_job(
            db,
            job_id,
            status="done",
            result={
                "storage_key": key,
                "mime_type": result.mime_type,
                "duration_seconds": result.duration_seconds,
                "is_mock": result.is_mock,
                "degraded": result.degraded,
                "provider": result.provider,
            },
        )
        db.commit()
        logger.info("TTS finished for job %s", job_id)
    except Exception as exc:
        logger.exception("TTS job %s failed", job_id)
        db.rollback()
        _set_job(db, job_id, status="failed", error="Audio could not be generated")
        db.commit()
    finally:
        db.close()


def _process_reminders() -> None:
    db = SessionLocal()
    try:
        send_due_reminders(db)
    except Exception:
        logger.exception("Reminder run failed")
        db.rollback()
    finally:
        db.close()


def _process_purge() -> None:
    db = SessionLocal()
    try:
        purge_expired(db)
    except Exception:
        logger.exception("Purge run failed")
        db.rollback()
    finally:
        db.close()


async def ocr_document(ctx, document_id: str) -> None:
    await asyncio.to_thread(_process_ocr, ctx["job_id"], document_id)


async def generate_tts(
    ctx, user_id: str, text: str, language: str, speaker: str | None = None
) -> None:
    await asyncio.to_thread(_process_tts, ctx["job_id"], user_id, text, language, speaker)


async def send_reminders_job(ctx) -> None:
    await asyncio.to_thread(_process_reminders)


async def purge_deleted_job(ctx) -> None:
    await asyncio.to_thread(_process_purge)


async def on_startup(ctx) -> None:
    init_db()
    logger.info("NyayaDost worker is ready")


async def on_shutdown(ctx) -> None:
    engine.dispose()
    logger.info("NyayaDost worker stopped")


class WorkerSettings:
    functions = [ocr_document, generate_tts, send_reminders_job, purge_deleted_job]
    cron_jobs = [
        cron(send_reminders_job, minute={0, 15, 30, 45}),
        cron(purge_deleted_job, hour=3, minute=30),
    ]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    on_startup = on_startup
    on_shutdown = on_shutdown
    max_jobs = 4
    job_timeout = 600
    keep_result = 3600
    health_check_interval = 60
