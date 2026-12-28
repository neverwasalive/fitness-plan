"""Перевірка access-токена, який видав auth-service."""

import uuid
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import config

# Клієнт сам кешує ключі та перечитує їх, коли бачить новий kid.
_keys = jwt.PyJWKClient(config.JWKS_URL, timeout=5)
_bearer = HTTPBearer(auto_error=False)


def current_user_id(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> uuid.UUID:
    unauthorized = HTTPException(
        401, "not_authenticated", headers={"WWW-Authenticate": "Bearer"}
    )
    if credentials is None:
        raise unauthorized
    token = credentials.credentials
    try:
        claims = jwt.decode(
            token,
            _keys.get_signing_key_from_jwt(token),
            algorithms=["ES256"],
            audience=config.JWT_AUDIENCE,
            issuer=config.JWT_ISSUER,
            options={"require": ["exp", "sub"]},
        )
        return uuid.UUID(claims["sub"])
    except jwt.PyJWKClientConnectionError:
        # Токен може бути правильним, просто зараз його нічим перевірити.
        raise HTTPException(503, "auth_unavailable") from None
    except (jwt.PyJWTError, ValueError):
        raise unauthorized from None


UserId = Annotated[uuid.UUID, Depends(current_user_id)]
