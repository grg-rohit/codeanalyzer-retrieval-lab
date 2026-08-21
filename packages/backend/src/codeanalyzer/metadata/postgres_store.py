"""PostgresMetadataStore — concrete MetadataStore backed by PostgreSQL (Phase 7).

Same upsert-by-id semantics as SQLiteMetadataStore, but every table also
carries a tenant_id column and every read/write is scoped to it when a
tenant_id is supplied. Row-Level Security policies (see alembic migration
0003) provide defense-in-depth at the database layer: even a query that
forgets to filter by tenant_id will not leak rows across tenants, as long
as ``app.tenant_id`` is set on the session (see ``_set_tenant_context``).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from codeanalyzer.db.models import RelationshipModel
from codeanalyzer.db.postgres_session import create_all_tables, get_session
from codeanalyzer.metadata._shared import MODEL_MAP, model_for, row_to_dict
from codeanalyzer.providers.metadata_store import MetadataStore


async def _set_tenant_context(session: AsyncSession, tenant_id: str | None) -> None:
    """Set the ``app.tenant_id`` session variable consumed by RLS policies."""
    await session.execute(
        text("SELECT set_config('app.tenant_id', :tid, true)"),
        {"tid": tenant_id or ""},
    )


class PostgresMetadataStore(MetadataStore):
    """MetadataStore backed by PostgreSQL (asyncpg + SQLAlchemy async)."""

    name = "postgres"

    async def initialize(self) -> None:
        """Create all tables if they do not exist (idempotent).

        In production, Alembic migrations (ALEMBIC_DB=postgres) are the
        source of truth; create_all is a convenience fallback for
        environments where migrations have not been run yet (mirrors
        SQLiteMetadataStore's behaviour).
        """
        await create_all_tables()

    async def close(self) -> None:
        from codeanalyzer.db.postgres_session import dispose_engine

        await dispose_engine()

    async def upsert_entity(
        self,
        entity_type: str,
        entity_id: str,
        data: dict[str, Any],
        *,
        tenant_id: str | None = None,
    ) -> None:
        model = model_for(entity_type)
        row_data = {**data, "id": entity_id, "tenant_id": tenant_id or "local"}
        valid_cols = {c.name for c in model.__table__.columns}
        row_data = {k: v for k, v in row_data.items() if k in valid_cols}

        async with get_session() as session:
            await _set_tenant_context(session, tenant_id)
            stmt = (
                pg_insert(model)
                .values(**row_data)
                .on_conflict_do_update(
                    index_elements=["id"],
                    set_={k: v for k, v in row_data.items() if k != "id"},
                )
            )
            await session.execute(stmt)

    async def get_entity(
        self,
        entity_type: str,
        entity_id: str,
        *,
        tenant_id: str | None = None,
    ) -> dict[str, Any] | None:
        model = model_for(entity_type)
        async with get_session() as session:
            await _set_tenant_context(session, tenant_id)
            stmt: Any = select(model).where(getattr(model, "id") == entity_id)  # noqa: B009
            if tenant_id is not None and hasattr(model, "tenant_id"):
                stmt = stmt.where(model.tenant_id == tenant_id)
            result = (await session.execute(stmt)).scalars().first()
            if result is None:
                return None
            return row_to_dict(result)

    async def list_entities(
        self,
        entity_type: str,
        *,
        filters: dict[str, Any] | None = None,
        tenant_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        model = model_for(entity_type)
        async with get_session() as session:
            await _set_tenant_context(session, tenant_id)
            stmt: Any = select(model)
            if tenant_id is not None and hasattr(model, "tenant_id"):
                stmt = stmt.where(model.tenant_id == tenant_id)
            if filters:
                for col_name, value in filters.items():
                    col = getattr(model, col_name, None)
                    if col is not None:
                        stmt = stmt.where(col == value)
            stmt = stmt.limit(limit).offset(offset)
            rows = (await session.execute(stmt)).scalars().all()
            return [row_to_dict(r) for r in rows]

    async def delete_entity(
        self,
        entity_type: str,
        entity_id: str,
        *,
        tenant_id: str | None = None,
    ) -> None:
        model = model_for(entity_type)
        async with get_session() as session:
            await _set_tenant_context(session, tenant_id)
            stmt: Any = select(model).where(getattr(model, "id") == entity_id)  # noqa: B009
            if tenant_id is not None and hasattr(model, "tenant_id"):
                stmt = stmt.where(model.tenant_id == tenant_id)
            row = (await session.execute(stmt)).scalars().first()
            if row is not None:
                await session.delete(row)

    async def delete_repository(
        self,
        repository_id: str,
        *,
        tenant_id: str | None = None,
    ) -> None:
        async with get_session() as session:
            await _set_tenant_context(session, tenant_id)
            for model in MODEL_MAP.values():
                if hasattr(model, "repository_id"):
                    stmt = delete(model).where(model.repository_id == repository_id)
                    if tenant_id is not None and hasattr(model, "tenant_id"):
                        stmt = stmt.where(model.tenant_id == tenant_id)
                    await session.execute(stmt)

    async def get_content_hash(
        self,
        entity_type: str,
        entity_id: str,
        *,
        tenant_id: str | None = None,
    ) -> str | None:
        model = model_for(entity_type)
        async with get_session() as session:
            await _set_tenant_context(session, tenant_id)
            stmt: Any = select(model).where(getattr(model, "id") == entity_id)  # noqa: B009
            if tenant_id is not None and hasattr(model, "tenant_id"):
                stmt = stmt.where(model.tenant_id == tenant_id)
            result = (await session.execute(stmt)).scalars().first()
            if result is None:
                return None
            return getattr(result, "content_hash", None)

    async def upsert_relationship(
        self,
        rel_id: str,
        repository_id: str,
        source_entity: str,
        target_entity: str,
        relationship_type: str,
        *,
        branch: str = "main",
        commit_hash: str = "",
        source_file: str | None = None,
        confidence: float = 1.0,
        extra: str | None = None,
        tenant_id: str | None = None,
    ) -> None:
        row_data = {
            "id": rel_id,
            "tenant_id": tenant_id or "local",
            "repository_id": repository_id,
            "branch": branch,
            "commit_hash": commit_hash,
            "source_entity": source_entity,
            "target_entity": target_entity,
            "relationship_type": relationship_type,
            "source_file": source_file,
            "confidence": confidence,
            "extra": extra,
        }
        async with get_session() as session:
            await _set_tenant_context(session, tenant_id)
            stmt = (
                pg_insert(RelationshipModel)
                .values(**row_data)
                .on_conflict_do_update(
                    index_elements=["id"],
                    set_={k: v for k, v in row_data.items() if k != "id"},
                )
            )
            await session.execute(stmt)

    async def list_relationships(
        self,
        repository_id: str | None = None,
        *,
        relationship_type: str | None = None,
        source_entity: str | None = None,
        tenant_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        async with get_session() as session:
            await _set_tenant_context(session, tenant_id)
            stmt: Any = select(RelationshipModel)
            if tenant_id is not None:
                stmt = stmt.where(RelationshipModel.tenant_id == tenant_id)
            if repository_id:
                stmt = stmt.where(RelationshipModel.repository_id == repository_id)
            if relationship_type:
                stmt = stmt.where(RelationshipModel.relationship_type == relationship_type)
            if source_entity:
                stmt = stmt.where(RelationshipModel.source_entity == source_entity)
            stmt = stmt.limit(limit).offset(offset)
            rows = (await session.execute(stmt)).scalars().all()
            return [row_to_dict(r) for r in rows]

    async def is_available(self) -> bool:
        try:
            async with get_session() as session:
                await session.execute(text("SELECT 1"))
            return True
        except Exception:
            return False
