"""Postgres connection and session management.

The app uses a small synchronous SQLAlchemy session per request. That is enough
for the current traffic profile and keeps the API code easy to read. When load
grows, move the heavy work (OCR, TTS, reminders) to the worker, which is already
done in ``server/worker.py``.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from server.config import get_settings

logger = logging.getLogger(__name__)

settings = get_settings()

_engine_kwargs: dict[str, Any] = {"pool_pre_ping": True, "future": True}
if settings.database_url.startswith("sqlite"):
    _engine_kwargs["connect_args"] = {"check_same_thread": False}
else:
    _engine_kwargs.update({"pool_size": 5, "max_overflow": 10})

engine = create_engine(settings.database_url, **_engine_kwargs)
SessionLocal = sessionmaker(
    bind=engine, autoflush=False, expire_on_commit=False, class_=Session
)


class Base(DeclarativeBase):
    """Declarative base for all tables."""


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def init_db() -> None:
    """Create tables that do not exist yet.

    This is deliberately simple for the first run. Before production, replace
    it with Alembic migrations so schema changes are versioned and reversible.
    """
    # Importing the models registers them on Base.metadata.
    from server import db_models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    logger.info("Database schema is ready")


def check_database() -> bool:
    from sqlalchemy import text

    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception as exc:  # pragma: no cover - depends on local services
        logger.warning("Database is not reachable: %s", exc)
        return False
