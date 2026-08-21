"""FastAPI dependency that resolves the current tenant/user from a JWT.

Design decision: auth is gated by RUNTIME_MODE, the same switch that already
selects every other backend in this codebase (metadata store, graph store,
LLM, queue). In local/auto mode CodeAnalyzer is a single-user, offline tool
and every request is treated as belonging to the implicit "local" tenant —
no token required. In cloud/hybrid mode, every /api/v1 route requires a
valid Bearer access token and resolves a real tenant_id from it.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Header, HTTPException

from codeanalyzer.auth.jwt import TokenError, decode_token
from codeanalyzer.config import get_settings

LOCAL_TENANT_ID = "local"


@dataclass(frozen=True)
class TenantContext:
    tenant_id: str
    user_id: str
    username: str


async def get_current_tenant(
    authorization: str | None = Header(default=None),
) -> TenantContext:
    settings = get_settings()

    if settings.is_local_mode:
        return TenantContext(tenant_id=LOCAL_TENANT_ID, user_id=LOCAL_TENANT_ID, username=LOCAL_TENANT_ID)

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")

    token = authorization.removeprefix("Bearer ").strip()
    try:
        payload = decode_token(token, expected_type="access")
    except TokenError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    return TenantContext(tenant_id=payload.tenant_id, user_id=payload.sub, username=payload.username)
