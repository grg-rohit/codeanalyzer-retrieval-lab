"""MetadataStore — abstract interface for relational metadata backends.

Concrete implementations:
  - SQLiteMetadataStore    (local,  codeanalyzer.metadata.sqlite_store)
  - PostgresMetadataStore  (cloud,  codeanalyzer.metadata.postgres_store)
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class MetadataStore(ABC):
    """Abstract base class for relational metadata storage.

    Responsible for persisting normalized entities (repositories, files,
    classes, functions, …) and their scalar properties.  Graph relationships
    are handled by GraphStore; vector embeddings by VectorStore.

    All write operations use upsert semantics keyed on (entity_type, id).
    Cloud implementations must scope every record to a tenant_id.
    """

    name: str = "base"

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    @abstractmethod
    async def initialize(self) -> None:
        """Apply migrations / create tables if they do not exist."""

    @abstractmethod
    async def close(self) -> None:
        """Release connection pool / file handles."""

    # ── Generic entity CRUD ───────────────────────────────────────────────────

    @abstractmethod
    async def upsert_entity(
        self,
        entity_type: str,
        entity_id: str,
        data: dict[str, Any],
        *,
        tenant_id: str | None = None,
    ) -> None:
        """Insert or update a single entity record."""

    @abstractmethod
    async def get_entity(
        self,
        entity_type: str,
        entity_id: str,
        *,
        tenant_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Return a single entity record or None if not found."""

    @abstractmethod
    async def list_entities(
        self,
        entity_type: str,
        *,
        filters: dict[str, Any] | None = None,
        tenant_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Return a page of entity records, optionally filtered."""

    @abstractmethod
    async def delete_entity(
        self,
        entity_type: str,
        entity_id: str,
        *,
        tenant_id: str | None = None,
    ) -> None:
        """Hard-delete a single entity record."""

    @abstractmethod
    async def delete_repository(
        self,
        repository_id: str,
        *,
        tenant_id: str | None = None,
    ) -> None:
        """Hard-delete all entities belonging to *repository_id*."""

    # ── Content-hash helpers ──────────────────────────────────────────────────

    @abstractmethod
    async def get_content_hash(
        self,
        entity_type: str,
        entity_id: str,
        *,
        tenant_id: str | None = None,
    ) -> str | None:
        """Return the stored content hash for incremental scanning."""

    # ── Relationship edges (stored in the relational metadata store) ──────────

    @abstractmethod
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

    @abstractmethod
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

    # ── Health ────────────────────────────────────────────────────────────────

    @abstractmethod
    async def is_available(self) -> bool:
        """Return True if the backing store is reachable."""
