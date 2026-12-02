"""Background job queue helpers (arq + Redis).

The API never performs OCR or long text-to-speech inside the request. It writes
a ``BackgroundJob`` row, pushes the job to Redis, and returns the job id. The
worker picks it up and updates the row. The browser polls ``/api/jobs/{id}``.
"""

from __future__ import annotations

import logging

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings
from sqlalchemy.orm import Session

from server.config import get_settings
from server.db_models import BackgroundJob, new_id

logger = logging.getLogger(__name__)

_pool: ArqRedis | None = None


def create_job(db: Session, *, user_id: str, kind: str) -> BackgroundJob:
    job = BackgroundJob(id=new_id(), user_id=user_id, kind=kind, status="queued")
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def serialize_job(job: BackgroundJob) -> dict:
    return {
        "id": job.id,
        "kind": job.kind,
        "status": job.status,
        "result": job.result,
        "error": job.error,
        "created_at": job.created_at.isoformat(),
        "updated_at": job.updated_at.isoformat(),
    }


async def get_pool() -> ArqRedis:
    global _pool
    if _pool is None:
        _pool = await create_pool(RedisSettings.from_dsn(get_settings().redis_url))
    return _pool


async def enqueue_job(job_id: str, function: str, **kwargs) -> bool:
    """Push a job and return False if Redis is unavailable."""
    try:
        pool = await get_pool()
        job = await pool.enqueue_job(function, _job_id=job_id, **kwargs)
        return job is not None
    except Exception as exc:
        logger.warning("Could not enqueue %s: %s", function, exc)
        return False


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.aclose()
        _pool = None
