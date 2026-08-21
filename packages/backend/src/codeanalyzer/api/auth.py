"""Auth endpoints — Phase 7. Mounted at the app root (not under /api/v1),
alongside /health, so they stay reachable without a token.

POST /auth/register       create a tenant (if needed) + user, returns tokens
POST /auth/login          exchange username/password for tokens
POST /auth/token/refresh  exchange a refresh token for a new access token
POST /auth/device/code    start the device authorization flow (headless CLI)
POST /auth/device/verify  approve a pending device code (human-in-the-loop step)
POST /auth/device/token   poll for the token once the device code is approved

NOTE: this module deliberately does NOT use
``from __future__ import annotations`` (unlike every other module in this
codebase). slowapi's ``@limiter.limit(...)`` decorator wraps each route
function; with postponed evaluation enabled, FastAPI resolves the wrapped
function's string annotations (e.g. "RegisterRequest") against the
*wrapper's* ``__globals__`` rather than this module's, and fails with
``PydanticUndefinedAnnotation`` since the wrapper is defined inside
slowapi's own module. This is a known FastAPI/slowapi interaction, not a
bug in this file — verified by reproducing it in isolation before removing
the import here.
"""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from codeanalyzer.auth import device_flow, store
from codeanalyzer.auth.jwt import (
    TokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
)
from codeanalyzer.config import get_settings
from codeanalyzer.middleware.rate_limit import get_limiter

router = APIRouter(prefix="/auth", tags=["auth"])
_limiter = get_limiter()
_auth_rate_limit = get_settings().rate_limit_auth


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    tenant_id: str


def _issue_tokens(*, user_id: str, tenant_id: str, username: str) -> TokenResponse:
    return TokenResponse(
        access_token=create_access_token(user_id=user_id, tenant_id=tenant_id, username=username),
        refresh_token=create_refresh_token(user_id=user_id, tenant_id=tenant_id, username=username),
        tenant_id=tenant_id,
    )


# ── Register / login ────────────────────────────────────────────────────────


class RegisterRequest(BaseModel):
    tenant_name: str
    username: str
    password: str


@router.post("/register", response_model=TokenResponse)
@_limiter.limit(_auth_rate_limit)
async def register(request: Request, body: RegisterRequest) -> TokenResponse:
    try:
        user = await store.create_user(
            tenant_name=body.tenant_name, username=body.username, password=body.password
        )
    except store.UsernameTakenError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _issue_tokens(user_id=user.id, tenant_id=user.tenant_id, username=user.username)


class LoginRequest(BaseModel):
    tenant_name: str
    username: str
    password: str


@router.post("/login", response_model=TokenResponse)
@_limiter.limit(_auth_rate_limit)
async def login(request: Request, body: LoginRequest) -> TokenResponse:
    user = await store.authenticate(
        tenant_name=body.tenant_name, username=body.username, password=body.password
    )
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return _issue_tokens(user_id=user.id, tenant_id=user.tenant_id, username=user.username)


class RefreshRequest(BaseModel):
    refresh_token: str


class AccessTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


@router.post("/token/refresh", response_model=AccessTokenResponse)
async def refresh_token(body: RefreshRequest) -> AccessTokenResponse:
    try:
        payload = decode_token(body.refresh_token, expected_type="refresh")
    except TokenError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    access_token = create_access_token(
        user_id=payload.sub, tenant_id=payload.tenant_id, username=payload.username
    )
    return AccessTokenResponse(access_token=access_token)


# ── Device authorization flow ─────────────────────────────────────────────


class DeviceCodeResponse(BaseModel):
    device_code: str
    user_code: str
    verification_uri: str
    expires_in: int
    interval: int = 5


@router.post("/device/code", response_model=DeviceCodeResponse)
async def device_code() -> DeviceCodeResponse:
    """Start the device authorization flow. No auth required."""
    record = device_flow.create_device_code()
    return DeviceCodeResponse(
        device_code=record.device_code,
        user_code=record.user_code,
        verification_uri="/auth/device/verify",
        expires_in=int(record.expires_at - record.created_at),
    )


class DeviceVerifyRequest(BaseModel):
    user_code: str
    tenant_name: str
    username: str
    password: str


@router.post("/device/verify")
async def device_verify(body: DeviceVerifyRequest) -> dict[str, str]:
    """Approve a pending device code. Called by the human, not the CLI itself."""
    user = await store.authenticate(
        tenant_name=body.tenant_name, username=body.username, password=body.password
    )
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    approved = device_flow.approve_user_code(
        body.user_code.upper(), tenant_id=user.tenant_id, user_id=user.id, username=user.username
    )
    if not approved:
        raise HTTPException(status_code=400, detail="Unknown or expired user_code")
    return {"status": "approved"}


class DeviceTokenRequest(BaseModel):
    device_code: str


@router.post("/device/token", response_model=TokenResponse)
async def device_token(body: DeviceTokenRequest) -> TokenResponse:
    record = device_flow.get_device_code(body.device_code)
    if record is None:
        raise HTTPException(status_code=400, detail="expired_token")
    if record.status == "pending":
        raise HTTPException(status_code=400, detail="authorization_pending")
    if record.status != "approved" or not record.tenant_id or not record.user_id:
        raise HTTPException(status_code=400, detail="access_denied")
    return _issue_tokens(user_id=record.user_id, tenant_id=record.tenant_id, username=record.username or "")
