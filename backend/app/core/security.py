from base64 import urlsafe_b64encode
from datetime import timedelta
from functools import lru_cache
from hashlib import sha256
from hmac import new
from secrets import token_urlsafe

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import VerificationError
from cryptography.fernet import Fernet

from app.core.config import settings
from app.database.base import utcnow

passwords = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2, type=Type.ID)
ACCESS_SECONDS = 300
SESSION_DAYS = 14


def key(purpose: str) -> bytes:
    return new(settings().secret_key.get_secret_value().encode(), purpose.encode(), sha256).digest()


def digest(value: str) -> str:
    return new(key("digest"), value.encode(), sha256).hexdigest()


def encryptor():
    return Fernet(urlsafe_b64encode(key("mfa")))


@lru_cache
def dummy_hash():
    return passwords.hash(token_urlsafe(32))


def check_password(stored: str, candidate: str) -> bool:
    try:
        return passwords.verify(stored, candidate)
    except VerificationError:
        return False


def access_token(session) -> str:
    now = utcnow()
    return jwt.encode(
        {
            "sub": session.user_id,
            "sid": session.id,
            "iat": now,
            "exp": now + timedelta(seconds=ACCESS_SECONDS),
            "iss": "raiz-beauty",
            "aud": "raiz-api",
        },
        key("jwt"),
        algorithm="HS256",
    )


def decode_access(value: str) -> dict:
    return jwt.decode(
        value,
        key("jwt"),
        algorithms=["HS256"],
        issuer="raiz-beauty",
        audience="raiz-api",
        options={"require": ["exp", "iss", "aud", "sub", "sid", "iat"]},
    )
