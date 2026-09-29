"""Password hashing and JWT issuance/verification.

Two entirely separate token families — customer and staff — signed with
different secrets, so a token minted for one can never be accepted by an
endpoint that expects the other. This is what RBAC-4 ("a staff token is
rejected by storefront routes and vice versa") actually rests on: it is not
a claim check that could be forgotten, it is a hard cryptographic boundary.

Ref: Master Plan WP03-T09.
"""
import uuid
from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import Any

import jwt
from jwt import PyJWTError as JWTError
from passlib.context import CryptContext
from pydantic import BaseModel

from app.core.config import get_settings

settings = get_settings()

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


class TokenAudience(str, Enum):
    CUSTOMER = "customer"
    STAFF = "staff"


class TokenType(str, Enum):
    ACCESS = "access"
    REFRESH = "refresh"


class DecodedToken(BaseModel):
    sub: str
    aud: TokenAudience
    token_type: TokenType
    jti: str
    role: str | None = None  # staff only: "owner" | "staff"
    exp: int


def _secret_for(aud: TokenAudience) -> str:
    return (
        settings.STAFF_JWT_SECRET
        if aud == TokenAudience.STAFF
        else settings.CUSTOMER_JWT_SECRET
    )


def create_token(
    *,
    subject: str,
    audience: TokenAudience,
    token_type: TokenType,
    role: str | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    if expires_delta is None:
        expires_delta = (
            timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
            if token_type == TokenType.ACCESS
            else timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
        )
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": subject,
        "aud": audience.value,
        "token_type": token_type.value,
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
    }
    if role is not None:
        payload["role"] = role
    return jwt.encode(payload, _secret_for(audience), algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str, *, audience: TokenAudience) -> DecodedToken:
    """Decode and validate a token against exactly one audience's secret.

    A token signed for TokenAudience.CUSTOMER will raise JWTError here when
    verified against TokenAudience.STAFF's secret (and vice versa) because
    the signature itself won't match — this is the RBAC-4 boundary, not the
    `aud` claim check below (which is a defense-in-depth belt, not the belt).
    """
    payload = jwt.decode(
        token,
        _secret_for(audience),
        algorithms=[settings.JWT_ALGORITHM],
        audience=audience.value,
        options={"require": ["exp", "sub", "aud", "jti", "token_type"]},
    )
    if payload.get("aud") != audience.value:
        raise JWTError("Token audience mismatch")
    return DecodedToken(**payload)
