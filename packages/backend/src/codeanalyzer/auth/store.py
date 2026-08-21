"""Tenant / user persistence for the auth flows.

Deliberately always backed by SQLite (db/session.py), even when
RUNTIME_MODE=cloud selects PostgresMetadataStore for code-entity data.
The auth control plane (who can log in) is a small, latency-insensitive
table that every worker/replica needs on startup; keeping it on the same
local SQLite file everything else already uses avoids a hard PostgreSQL
dependency just to authenticate, and matches this project's habit of
treating "the data being analysed" and "the system's own bookkeeping" as
separate concerns (e.g. queue/task state is similarly local-first).
Tables are created via the same Base.metadata as every other model (see
db/models.py TenantModel / UserModel).
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from codeanalyzer.auth.passwords import hash_password, verify_password
from codeanalyzer.db.models import TenantModel, UserModel


@asynccontextmanager
async def get_auth_session() -> AsyncIterator[AsyncSession]:
    from codeanalyzer.db.session import get_session as _get_session

    async with _get_session() as session:
        yield session


async def ensure_auth_tables() -> None:
    from codeanalyzer.db.session import create_all_tables

    await create_all_tables()


def _new_id(prefix: str, seed: str) -> str:
    salt = secrets.token_hex(8)
    return f"{prefix}-" + hashlib.sha256(f"{seed}::{salt}".encode()).hexdigest()[:20]


@dataclass(frozen=True)
class AuthUser:
    id: str
    tenant_id: str
    username: str


class UsernameTakenError(Exception):
    pass


async def get_or_create_tenant(name: str) -> str:
    """Return the tenant_id for *name*, creating the tenant if needed."""
    async with get_auth_session() as session:
        result = await session.execute(select(TenantModel).where(TenantModel.name == name))
        existing = result.scalars().first()
        if existing is not None:
            return existing.id
        tenant_id = _new_id("tenant", name)
        session.add(TenantModel(id=tenant_id, name=name))
        return tenant_id


async def create_user(*, tenant_name: str, username: str, password: str) -> AuthUser:
    """Create a user under *tenant_name* (created if it doesn't exist yet).

    Raises UsernameTakenError if the username is already registered
    within that tenant.
    """
    await ensure_auth_tables()
    tenant_id = await get_or_create_tenant(tenant_name)

    async with get_auth_session() as session:
        result = await session.execute(
            select(UserModel).where(
                UserModel.tenant_id == tenant_id, UserModel.username == username
            )
        )
        if result.scalars().first() is not None:
            raise UsernameTakenError(f"Username {username!r} already exists for this tenant")

        user_id = _new_id("user", f"{tenant_id}::{username}")
        session.add(
            UserModel(
                id=user_id,
                tenant_id=tenant_id,
                username=username,
                hashed_password=hash_password(password),
            )
        )
        return AuthUser(id=user_id, tenant_id=tenant_id, username=username)


async def authenticate(
    *, tenant_name: str, username: str, password: str
) -> AuthUser | None:
    """Verify credentials; returns the AuthUser on success, None otherwise."""
    await ensure_auth_tables()
    async with get_auth_session() as session:
        tenant_result = await session.execute(
            select(TenantModel).where(TenantModel.name == tenant_name)
        )
        tenant = tenant_result.scalars().first()
        if tenant is None:
            return None

        user_result = await session.execute(
            select(UserModel).where(
                UserModel.tenant_id == tenant.id, UserModel.username == username
            )
        )
        user = user_result.scalars().first()
        if user is None or not verify_password(password, user.hashed_password):
            return None
        return AuthUser(id=user.id, tenant_id=user.tenant_id, username=user.username)
