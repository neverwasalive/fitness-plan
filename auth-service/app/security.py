"""Паролі, ключ підпису та токени. Тут немає ні HTTP, ні бази даних."""

import hashlib
import json
import os
import secrets
import uuid
from datetime import UTC, datetime
from pathlib import Path

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

from . import config

# Параметри Argon2id з рекомендацій OWASP (19 МіБ, 2 проходи).
_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
_DUMMY_HASH = _hasher.hash(secrets.token_hex(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Для невідомого користувача (None) рахуємо хеш так само довго,
    щоб за часом відповіді не можна було вгадати, чи є такий email."""
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except VerifyMismatchError:
        return False
    return password_hash is not None


def _load_private_key() -> ec.EllipticCurvePrivateKey:
    path = Path(config.JWT_KEY_FILE)
    if not path.exists():
        pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(pem)
    return serialization.load_pem_private_key(path.read_bytes(), password=None)


_private_key = _load_private_key()
_public_key = _private_key.public_key()
_public_jwk = json.loads(ECAlgorithm.to_jwk(_public_key))
_KID = hashlib.sha256(_public_jwk["x"].encode()).hexdigest()[:16]

JWKS = {"keys": [{**_public_jwk, "kid": _KID, "use": "sig", "alg": "ES256"}]}


def create_access_token(user_id: uuid.UUID, session_id: uuid.UUID) -> str:
    now = datetime.now(UTC)
    claims = {
        "iss": config.JWT_ISSUER,
        "aud": config.JWT_AUDIENCE,
        "sub": str(user_id),
        "sid": str(session_id),
        "iat": now,
        "exp": now + config.ACCESS_TTL,
    }
    return jwt.encode(claims, _private_key, algorithm="ES256", headers={"kid": _KID})


def read_session_id(access_token: str) -> uuid.UUID:
    """Кидає jwt.InvalidTokenError, якщо токен підроблений або прострочений."""
    claims = jwt.decode(
        access_token,
        _public_key,
        algorithms=["ES256"],
        audience=config.JWT_AUDIENCE,
        issuer=config.JWT_ISSUER,
        options={"require": ["exp", "sub", "sid"]},
    )
    return uuid.UUID(claims["sid"])


def new_refresh_secret() -> str:
    return secrets.token_urlsafe(32)


def hash_refresh_secret(secret: str) -> str:
    # Секрет випадковий (256 біт), тому повільний хеш тут не потрібен.
    return hashlib.sha256(secret.encode()).hexdigest()
