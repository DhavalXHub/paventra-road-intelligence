"""JWT and password hashing utilities."""
import asyncio
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
from jose import JWTError, jwt

from app.core.config import settings


def hash_password(password: str) -> str:
    pwd_bytes = password.encode("utf-8")[:72]
    return bcrypt.hashpw(pwd_bytes, bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8")[:72],
            hashed_password.encode("utf-8"),
        )
    except Exception:
        return False


_DUMMY_HASH: str | None = None


def _dummy_hash() -> str:
    """A hash of a random value, used to spend the same time for unknown accounts."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password(secrets.token_urlsafe(16))
    return _DUMMY_HASH


async def verify_password_async(plain_password: str, hashed_password: str | None) -> bool:
    """bcrypt verification off the event loop.

    With ``hashed_password=None`` (unknown account) a dummy hash is verified instead and the
    result is always False, so response time does not reveal whether an e-mail is registered.
    """
    def _run() -> bool:
        if not hashed_password:
            verify_password(plain_password, _dummy_hash())
            return False
        return verify_password(plain_password, hashed_password)

    return await asyncio.to_thread(_run)


async def hash_password_async(password: str) -> str:
    """bcrypt hashing (~0.25 s of CPU) off the event loop."""
    return await asyncio.to_thread(hash_password, password)


def create_access_token(subject: Any, expires_delta: timedelta | None = None) -> str:
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    payload = {"sub": str(subject), "exp": expire, "type": "access"}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_refresh_token(subject: Any) -> str:
    expire = datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    payload = {"sub": str(subject), "exp": expire, "type": "refresh"}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


ACCESS_TOKEN_TYPE = "access"
REFRESH_TOKEN_TYPE = "refresh"


def decode_token(token: str, expected_type: str | None = ACCESS_TOKEN_TYPE) -> dict:
    """Decode and validate a JWT. Raises JWTError on any failure.

    * The signature, the ``exp`` claim and a non-empty ``sub`` claim are required.
    * ``expected_type`` pins the token purpose (``access`` by default). A refresh
      token therefore cannot authenticate an API call. Pass ``None`` only for
      tooling that must inspect a token of any type.
    """
    payload = jwt.decode(
        token,
        settings.SECRET_KEY,
        algorithms=[settings.ALGORITHM],
        options={"require_exp": True, "require_sub": True},
    )
    if not isinstance(payload.get("sub"), str) or not payload["sub"]:
        raise JWTError("Token subject is missing")
    if expected_type is not None and payload.get("type") != expected_type:
        raise JWTError(f"Unexpected token type (expected '{expected_type}')")
    return payload
