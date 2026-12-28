"""Життєвий цикл сесії: відкриття, ротація refresh-токена, перевірка запиту."""

import hmac
import uuid
from datetime import UTC, datetime
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete
from sqlalchemy.orm import Session

from . import config, security
from .db import Db
from .models import LoginSession, User
from .schemas import TokenOut

COOKIE_NAME = "refresh_token"
COOKIE_PATH = "/api/auth"

_bearer = HTTPBearer(auto_error=False)


def _issue(response: Response, session: LoginSession, secret: str) -> TokenOut:
    response.set_cookie(
        COOKIE_NAME,
        f"{session.id}.{secret}",
        expires=session.expires_at.astimezone(UTC),
        path=COOKIE_PATH,
        httponly=True,
        secure=config.COOKIE_SECURE,
        samesite="strict",
    )
    response.headers["Cache-Control"] = "no-store"
    return TokenOut(
        access_token=security.create_access_token(session.user_id, session.id),
        expires_in=int(config.ACCESS_TTL.total_seconds()),
    )


def clear_cookie(response: Response) -> None:
    response.delete_cookie(
        COOKIE_NAME,
        path=COOKIE_PATH,
        httponly=True,
        secure=config.COOKIE_SECURE,
        samesite="strict",
    )


def open_session(db: Session, response: Response, user: User) -> TokenOut:
    now = datetime.now(UTC)
    db.execute(
        delete(LoginSession).where(
            LoginSession.user_id == user.id, LoginSession.expires_at <= now
        )
    )
    secret = security.new_refresh_secret()
    session = LoginSession(
        user_id=user.id,
        refresh_hash=security.hash_refresh_secret(secret),
        rotated_at=now,
        expires_at=now + config.SESSION_TTL,
    )
    db.add(session)
    db.commit()
    return _issue(response, session, secret)


def find_by_cookie(
    db: Session, cookie: str | None
) -> tuple[LoginSession | None, str]:
    """Знаходить сесію за cookie і блокує її рядок до кінця транзакції.
    Секрет тут ще не перевірений."""
    session_id, _, secret = (cookie or "").partition(".")
    try:
        key = uuid.UUID(session_id)
    except ValueError:
        return None, ""
    return db.get(LoginSession, key, with_for_update=True), secret


def rotate(db: Session, response: Response, cookie: str | None) -> TokenOut | None:
    """Міняє refresh-токен на новий. None означає, що треба увійти знову."""
    session, secret = find_by_cookie(db, cookie)
    if session is None:
        return None

    now = datetime.now(UTC)
    presented = security.hash_refresh_secret(secret)
    is_current = hmac.compare_digest(presented, session.refresh_hash)
    is_just_replaced = (
        session.previous_hash is not None
        and hmac.compare_digest(presented, session.previous_hash)
        and now - session.rotated_at <= config.REFRESH_GRACE
    )
    if session.expires_at <= now or not (is_current or is_just_replaced):
        # Старий токен після ротації означає, що його, ймовірно, вкрали.
        db.delete(session)
        db.commit()
        return None

    new_secret = security.new_refresh_secret()
    session.previous_hash = session.refresh_hash
    session.refresh_hash = security.hash_refresh_secret(new_secret)
    session.rotated_at = now
    db.commit()
    return _issue(response, session, new_secret)


def current_session(
    db: Db,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> LoginSession:
    unauthorized = HTTPException(
        401, "not_authenticated", headers={"WWW-Authenticate": "Bearer"}
    )
    if credentials is None:
        raise unauthorized
    try:
        session_id = security.read_session_id(credentials.credentials)
    except (jwt.InvalidTokenError, ValueError):
        raise unauthorized from None
    # Сесію звіряємо з базою, тому після виходу токен тут одразу недійсний.
    session = db.get(LoginSession, session_id)
    if session is None or session.expires_at <= datetime.now(UTC):
        raise unauthorized
    return session


CurrentSession = Annotated[LoginSession, Depends(current_session)]


def current_user(db: Db, session: CurrentSession) -> User:
    user = db.get(User, session.user_id)
    if user is None:
        raise HTTPException(401, "not_authenticated")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
