"""VectorStore — abstract interface for vector database backends.

Concrete implementation:
  - QdrantVectorStore  (codeanalyzer.vector.qdrant_store)
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class VectorPoint:
    """A single vector with its payload metadata."""

    id: str
    vector: list[float]
    payload: dict[str, Any] = field(default_factory=dict)
    # Required payload fields (enforced at the application layer):
    #   entity_id, entity_type, file_path, start_line, end_line, repository_id


@dataclass
class SearchResult:
    """A ranked result from a vector similarity search."""

    id: str
    score: float
    payload: dict[str, Any] = field(default_factory=dict)


class VectorStore(ABC):
    """Abstract base class for all vector store backends.

    Each repository gets its own collection.  All operations are scoped to a
    named collection so data from different repositories never mixes.
    """

    name: str = "base"

    # ── Collection management ─────────────────────────────────────────────────

    @abstractmethod
    async def ensure_collection(self, collection: str, dimension: int) -> None:
        """Create *collection* if it does not already exist."""

    @abstractmethod
    async def delete_collection(self, collection: str) -> None:
        """Permanently delete *collection* and all its vectors."""

    # ── Write ─────────────────────────────────────────────────────────────────

    @abstractmethod
    async def upsert(self, collection: str, points: list[VectorPoint]) -> None:
        """Upsert a batch of *points* into *collection* (idempotent by id)."""

    @abstractmethod
    async def delete(self, collection: str, ids: list[str]) -> None:
        """Delete vectors by *ids* from *collection*."""

    # ── Read ──────────────────────────────────────────────────────────────────

    @abstractmethod
    async def search(
        self,
        collection: str,
        query_vector: list[float],
        *,
        top_k: int = 10,
        score_threshold: float = 0.0,
        filter_payload: dict[str, Any] | None = None,
    ) -> list[SearchResult]:
        """Return the *top_k* most similar vectors to *query_vector*.

        Args:
            filter_payload: Optional exact-match filter applied on payload fields.
        """

    @abstractmethod
    async def count(self, collection: str) -> int:
        """Return the number of vectors in *collection*."""

    # ── Health ────────────────────────────────────────────────────────────────

    @abstractmethod
    async def is_available(self) -> bool:
        """Return True if the backing store is reachable."""
