"""Shared FastAPI dependencies for authenticated routes."""

from __future__ import annotations

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from server.db import get_db
from server.db_models import AuthSession, User
from server.errors import AppError
from server.services.auth import get_user_from_token, read_session_token


def current_user_optional(
    request: Request,
    db: Session = Depends(get_db),
) -> User | None:
    found = get_user_from_token(db, read_session_token(request), request)
    return found[0] if found else None


def current_session_optional(
    request: Request,
    db: Session = Depends(get_db),
) -> tuple[User, AuthSession] | None:
    return get_user_from_token(db, read_session_token(request), request)


def require_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    found = get_user_from_token(db, read_session_token(request), request)
    if found is None:
        raise AppError(
            "auth_required",
            "Sign in to use My Cases.",
            hint="Enter your mobile number to get a one-time code. Your saved cases stay private to you.",
            status_code=401,
        )
    return found[0]
