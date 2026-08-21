"""JWT issuing and verification — HS256 access + refresh tokens.

Access tokens are short-lived (ACCESS_TOKEN_EXPIRE_MINUTES) and carry the
tenant_id/user_id/username claims consumed by auth/middleware.py. Refresh
tokens are long-lived (REFRESH_TOKEN_EXPIRE_DAYS) and can only be exchanged
for a new access token via /auth/token/refresh — they are never accepted
directly by protected routes (enforced via the "type" claim).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from jose import JWTError, jwt

from codeanalyzer.config import get_settings


class TokenError(Exception):
    """Raised when a token is missing, malformed, expired, or the wrong type."""


@dataclass(frozen=True)
class TokenPayload:
    sub: str  # user_id
    tenant_id: str
    username: str
    type: str  # "access" | "refresh"
    exp: int


def _encode(*, sub: str, tenant_id: str, username: str, token_type: str, expires_delta: timedelta) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    claims = {
        "sub": sub,
        "tenant_id": tenant_id,
        "username": username,
        "type": token_type,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
    }
    return jwt.encode(claims, settings.secret_key, algorithm=settings.jwt_algorithm)


def create_access_token(*, user_id: str, tenant_id: str, username: str) -> str:
    settings = get_settings()
    return _encode(
        sub=user_id,
        tenant_id=tenant_id,
        username=username,
        token_type="access",
        expires_delta=timedelta(minutes=settings.access_token_expire_minutes),
    )


def create_refresh_token(*, user_id: str, tenant_id: str, username: str) -> str:
    settings = get_settings()
    return _encode(
        sub=user_id,
        tenant_id=tenant_id,
        username=username,
        token_type="refresh",
        expires_delta=timedelta(days=settings.refresh_token_expire_days),
    )


def decode_token(token: str, *, expected_type: str | None = None) -> TokenPayload:
    """Decode and validate a JWT. Raises TokenError on any problem."""
    settings = get_settings()
    try:
        claims = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
    except JWTError as exc:
        raise TokenError("Invalid or expired token") from exc

    try:
        payload = TokenPayload(
            sub=claims["sub"],
            tenant_id=claims["tenant_id"],
            username=claims["username"],
            type=claims["type"],
            exp=claims["exp"],
        )
    except KeyError as exc:
        raise TokenError(f"Token missing required claim: {exc}") from exc

    if expected_type is not None and payload.type != expected_type:
        raise TokenError(f"Expected a {expected_type} token, got {payload.type}")

    return payload
