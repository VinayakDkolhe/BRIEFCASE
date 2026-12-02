"""Background job status and encrypted audio download."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from server.config import get_settings
from server.db import get_db
from server.db_models import BackgroundJob
from server.errors import AppError, RateLimitError
from server.jobs import create_job, enqueue_job, serialize_job
from server.models import JobResponse, TTSJobRequest
from server.routers.deps import require_user
from server.services.object_store import get_object_store
from server.services.ratelimit import client_identifier, get_rate_limiter

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/jobs", tags=["jobs"])


def _enforce(request: Request, user_id: str, limit: int) -> None:
    settings = get_settings()
    key = f"jobs:{user_id}:{client_identifier(request)}"
    result = get_rate_limiter().check(key, limit, settings.rate_limit_window_seconds)
    if not result.allowed:
        raise RateLimitError(result.retry_after)


def _owned_job(db: Session, user, job_id: str) -> BackgroundJob:  # noqa: ANN001
    job = db.scalars(
        select(BackgroundJob).where(
            BackgroundJob.id == job_id, BackgroundJob.user_id == user.id
        )
    ).first()
    if job is None:
        raise AppError(
            "job_not_found",
            "That background job could not be found.",
            hint="Start the audio again from the case.",
            status_code=404,
        )
    return job


@router.post("/tts", response_model=JobResponse, status_code=202)
async def create_tts_job(
    payload: TTSJobRequest,
    request: Request,
    user=Depends(require_user),
    db: Session = Depends(get_db),
) -> JobResponse:
    settings = get_settings()
    _enforce(request, user.id, settings.rate_limit_voice)
    job = create_job(db, user_id=user.id, kind="tts")
    queued = await enqueue_job(
        job.id,
        "generate_tts",
        user_id=user.id,
        text=payload.text,
        language=payload.language,
        speaker=payload.speaker,
    )
    if not queued:
        job.status = "failed"
        job.error = (
            "The background worker is not running. Start it, or use the "
            "in-browser voice while it is offline."
        )
        db.commit()
        db.refresh(job)
        logger.warning("TTS job %s could not be queued", job.id)
    return JobResponse(**serialize_job(job))


@router.get("", response_model=list[JobResponse])
def list_jobs(
    user=Depends(require_user),
    db: Session = Depends(get_db),
) -> list[JobResponse]:
    rows = db.scalars(
        select(BackgroundJob)
        .where(BackgroundJob.user_id == user.id)
        .order_by(BackgroundJob.created_at.desc())
        .limit(20)
    ).all()
    return [JobResponse(**serialize_job(job)) for job in rows]


@router.get("/{job_id}", response_model=JobResponse)
def job_status(
    job_id: str,
    user=Depends(require_user),
    db: Session = Depends(get_db),
) -> JobResponse:
    return JobResponse(**serialize_job(_owned_job(db, user, job_id)))


@router.get("/{job_id}/audio")
def job_audio(
    job_id: str,
    user=Depends(require_user),
    db: Session = Depends(get_db),
) -> Response:
    job = _owned_job(db, user, job_id)
    if job.status != "done" or not job.result:
        raise AppError(
            "audio_not_ready",
            "The audio is not ready yet.",
            hint="Wait a moment and refresh the case.",
            status_code=409,
        )
    key = job.result.get("storage_key")
    if not key:
        raise AppError(
            "audio_missing",
            "The audio file could not be found.",
            hint="Generate the audio again from the case.",
            status_code=404,
        )
    payload = get_object_store().get(key)
    mime = str(job.result.get("mime_type") or "audio/mpeg")
    suffix = "mp3" if "mpeg" in mime else "wav"
    return Response(
        content=payload,
        media_type=mime,
        headers={
            "Content-Disposition": f'inline; filename="nyayadost-audio.{suffix}"',
            "Cache-Control": "no-store",
        },
    )
