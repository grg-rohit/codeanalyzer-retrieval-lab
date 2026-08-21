"""SQLiteMetadataStore - concrete MetadataStore backed by SQLite via SQLAlchemy async.

All writes are upserts keyed on (entity_type, id).
The store calls create_all_tables() on first initialize() so it can run
without a separate Alembic migration step in tests.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from codeanalyzer.db.models import RelationshipModel
from codeanalyzer.db.session import create_all_tables, get_session
from codeanalyzer.metadata._shared import model_for as _model_for
from codeanalyzer.metadata._shared import row_to_dict as _row_to_dict
from codeanalyzer.providers.metadata_store import MetadataStore


class SQLiteMetadataStore(MetadataStore):
    """MetadataStore backed by SQLite (aiosqlite + SQLAlchemy async)."""

    name = "sqlite"

    async def initialize(self) -> None:
        """Create all tables if they do not exist (idempotent)."""
        await create_all_tables()

    async def close(self) -> None:
        from codeanalyzer.db.session import dispose_engine

        await dispose_engine()

    async def upsert_entity(
        self,
        entity_type: str,
        entity_id: str,
        data: dict[str, Any],
        *,
        tenant_id: str | None = None,
    ) -> None:
        model = _model_for(entity_type)
        row_data = {**data, "id": entity_id, "tenant_id": tenant_id or "local"}
        # Remove keys that are not valid columns
        valid_cols = {c.name for c in model.__table__.columns}
        row_data = {k: v for k, v in row_data.items() if k in valid_cols}

        async with get_session() as session:
            stmt = (
                sqlite_insert(model)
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
        model = _model_for(entity_type)
        async with get_session() as session:
            stmt: Any = select(model).where(getattr(model, "id") == entity_id)  # noqa: B009
            if tenant_id is not None and hasattr(model, "tenant_id"):
                stmt = stmt.where(model.tenant_id == tenant_id)
            result = (await session.execute(stmt)).scalars().first()
            if result is None:
                return None
            return _row_to_dict(result)

    async def list_entities(
        self,
        entity_type: str,
        *,
        filters: dict[str, Any] | None = None,
        tenant_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        model = _model_for(entity_type)
        async with get_session() as session:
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
            return [_row_to_dict(r) for r in rows]

    async def delete_entity(
        self,
        entity_type: str,
        entity_id: str,
        *,
        tenant_id: str | None = None,
    ) -> None:
        model = _model_for(entity_type)
        async with get_session() as session:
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
        from codeanalyzer.metadata._shared import MODEL_MAP as _MODEL_MAP

        async with get_session() as session:
            for model in _MODEL_MAP.values():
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
        model = _model_for(entity_type)
        async with get_session() as session:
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
        """Insert or update a single relationship record."""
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
            stmt = (
                sqlite_insert(RelationshipModel)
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
        """Return relationships with optional filters."""
        async with get_session() as session:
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
            return [_row_to_dict(r) for r in rows]

    async def is_available(self) -> bool:
        try:
            async with get_session() as session:
                await session.execute(text("SELECT 1"))
            return True
        except Exception:
            return False
