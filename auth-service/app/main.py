"""Сервіс аутентифікації та авторизації (пункт 7.a)."""

import threading
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Cookie, FastAPI, HTTPException, Response
from fastapi.responses import JSONResponse
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError

from . import events, metrics, security, sessions
from .db import Db, engine
from .models import Base, LoginSession, User
from .schemas import (
    DeleteAccountIn,
    LoginIn,
    PasswordChangeIn,
    ProfileOut,
    ProfilePatch,
    RegisterIn,
    TokenOut,
)
from .sessions import CurrentSession, CurrentUser


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    stop = threading.Event()
    publisher = threading.Thread(target=events.publish, args=(stop,), daemon=True)
    publisher.start()
    yield
    stop.set()
    publisher.join(timeout=5)


app = FastAPI(
    title="Фітнес-план: сервіс аутентифікації та авторизації",
    lifespan=lifespan,
    docs_url="/api/auth/docs",
    openapi_url="/api/auth/openapi.json",
    redoc_url=None,
)
metrics.setup(app)

RefreshCookie = Annotated[str | None, Cookie(alias=sessions.COOKIE_NAME)]


# Реєстрація, вхід, вихід


@app.post("/api/auth/register", status_code=201, tags=["auth"])
def register(data: RegisterIn, response: Response, db: Db) -> TokenOut:
    user = User(
        email=data.email,
        password_hash=security.hash_password(data.password),
        full_name=data.full_name,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409, "email_taken") from None
    token = sessions.open_session(db, response, user)
    metrics.registered.inc()
    return token


@app.post("/api/auth/login", tags=["auth"])
def login(data: LoginIn, response: Response, db: Db) -> TokenOut:
    user = db.scalar(select(User).where(User.email == data.email))
    if not security.verify_password(data.password, user.password_hash if user else None):
        metrics.login_failed.inc()
        raise HTTPException(401, "wrong_credentials")
    metrics.login_ok.inc()
    return sessions.open_session(db, response, user)


@app.post("/api/auth/refresh", tags=["auth"], response_model=TokenOut)
def refresh(response: Response, db: Db, refresh_token: RefreshCookie = None):
    token = sessions.rotate(db, response, refresh_token)
    if token is None:
        denied = JSONResponse({"detail": "not_authenticated"}, status_code=401)
        sessions.clear_cookie(denied)
        return denied
    return token


@app.post("/api/auth/logout", status_code=204, tags=["auth"])
def logout(response: Response, db: Db, refresh_token: RefreshCookie = None) -> None:
    # Працює за cookie, а не за access-токеном: вийти можна й тоді, коли він прострочений.
    session, _ = sessions.find_by_cookie(db, refresh_token)
    if session is not None:
        db.delete(session)
        db.commit()
    sessions.clear_cookie(response)


@app.get("/api/auth/jwks.json", tags=["auth"])
def jwks() -> dict:
    """Публічний ключ, яким інші сервіси перевіряють access-токени."""
    return security.JWKS


# Профіль


@app.get("/api/users/me", tags=["profile"], response_model=ProfileOut)
def get_profile(user: CurrentUser):
    return user


@app.patch("/api/users/me", tags=["profile"], response_model=ProfileOut)
def update_profile(data: ProfilePatch, user: CurrentUser, db: Db):
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(user, field, value)
    db.commit()
    return user


@app.put("/api/users/me/password", status_code=204, tags=["profile"])
def change_password(
    data: PasswordChangeIn, user: CurrentUser, session: CurrentSession, db: Db
) -> None:
    if not security.verify_password(data.current_password, user.password_hash):
        raise HTTPException(403, "wrong_password")
    user.password_hash = security.hash_password(data.new_password)
    # Новий пароль завершує сесії на всіх інших пристроях.
    db.execute(
        delete(LoginSession).where(
            LoginSession.user_id == user.id, LoginSession.id != session.id
        )
    )
    db.commit()


@app.delete("/api/users/me", status_code=204, tags=["profile"])
def delete_account(
    data: DeleteAccountIn, user: CurrentUser, response: Response, db: Db
) -> None:
    if not security.verify_password(data.password, user.password_hash):
        raise HTTPException(403, "wrong_password")
    events.user_deleted(db, user.id)
    db.execute(delete(User).where(User.id == user.id))
    db.commit()
    sessions.clear_cookie(response)


@app.get("/health", include_in_schema=False)
def health(db: Db) -> dict:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}
