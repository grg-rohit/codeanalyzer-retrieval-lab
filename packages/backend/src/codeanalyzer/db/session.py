"""SQLAlchemy async engine and session factory.

Usage:
    async with get_session() as session:
        result = await session.execute(select(FileModel))

The engine is created lazily on first use and is shared across the process.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from codeanalyzer.config import get_settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def _get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        settings = get_settings()
        db_path = settings.sqlite_path
        if db_path == ":memory:":
            url = "sqlite+aiosqlite:///:memory:"
        else:
            resolved_path = Path(db_path).expanduser().resolve()
            resolved_path.parent.mkdir(parents=True, exist_ok=True)
            url = f"sqlite+aiosqlite:///{resolved_path.as_posix()}"
        _engine = create_async_engine(
            url,
            echo=False,
            connect_args={"check_same_thread": False},
        )
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=_get_engine(),
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


@asynccontextmanager
async def get_session() -> AsyncIterator[AsyncSession]:
    """Yield a transactional async session, committing on success."""
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def create_all_tables() -> None:
    """Create all tables defined in the ORM (idempotent â€” uses CREATE IF NOT EXISTS)."""
    from codeanalyzer.db.base import Base
    from codeanalyzer.db.models import _import_all_models  # noqa: F401

    engine = _get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def dispose_engine() -> None:
    """Dispose the engine (call at shutdown)."""
    global _engine, _session_factory
    if _engine:
        await _engine.dispose()
        _engine = None
        _session_factory = None


def reset_engine(db_path: str | None = None) -> None:
    """Force a new engine â€” used in tests to switch to an in-memory DB."""
    global _engine, _session_factory
    _engine = None
    _session_factory = None
    if db_path is not None:
        os.environ["SQLITE_PATH"] = db_path
        from codeanalyzer.config import get_settings

        get_settings.cache_clear()
