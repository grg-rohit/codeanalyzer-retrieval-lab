"""GraphStore — abstract interface for graph database backends.

Concrete implementations:
  - SQLiteGraphStore  (local lite mode, codeanalyzer.graph.sqlite_graph)
  - Neo4jGraphStore   (full mode,        codeanalyzer.graph.neo4j_graph)
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class GraphNode:
    """A node in the code graph."""

    id: str
    entity_type: str
    properties: dict[str, Any] = field(default_factory=dict)
    repository_id: str = ""
    branch: str = ""
    commit: str = ""
    content_hash: str = ""
    confidence: float = 1.0


@dataclass
class GraphEdge:
    """A directed relationship between two nodes."""

    source_id: str
    target_id: str
    relationship: str
    properties: dict[str, Any] = field(default_factory=dict)
    repository_id: str = ""
    branch: str = ""
    confidence: float = 1.0


@dataclass
class PathResult:
    """A path through the graph returned by a traversal query."""

    nodes: list[GraphNode]
    edges: list[GraphEdge]


class GraphStore(ABC):
    """Abstract base class for all graph backends.

    All write operations must be idempotent (upsert semantics).
    No implementation may expose raw Cypher or SQL query strings to callers.
    """

    name: str = "base"

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def initialize(self) -> None:  # noqa: B027
        """Create backing storage (tables, constraints) if not present. No-op by default."""

    # ── Write ─────────────────────────────────────────────────────────────────

    @abstractmethod
    async def upsert_node(self, node: GraphNode) -> None:
        """Insert or update a node by its *id*."""

    @abstractmethod
    async def upsert_edge(self, edge: GraphEdge) -> None:
        """Insert or update an edge identified by (source_id, target_id, relationship)."""

    @abstractmethod
    async def delete_node(self, node_id: str) -> None:
        """Delete a node and all its attached edges."""

    @abstractmethod
    async def delete_repository(self, repository_id: str) -> None:
        """Delete all nodes and edges belonging to *repository_id*."""

    # ── Read ──────────────────────────────────────────────────────────────────

    @abstractmethod
    async def get_node(self, node_id: str) -> GraphNode | None:
        """Return a single node or None if not found."""

    @abstractmethod
    async def get_neighbours(
        self,
        node_id: str,
        *,
        relationship: str | None = None,
        direction: str = "both",
        limit: int = 50,
    ) -> list[GraphNode]:
        """Return nodes connected to *node_id*.

        Args:
            relationship: Filter by relationship type, or None for all.
            direction: ``"in"``, ``"out"``, or ``"both"``.
            limit: Maximum number of neighbours to return.
        """

    @abstractmethod
    async def find_path(
        self,
        source_id: str,
        target_id: str,
        *,
        max_depth: int = 5,
    ) -> PathResult | None:
        """Return the shortest path between two nodes, or None."""

    @abstractmethod
    async def list_nodes(
        self,
        *,
        repository_id: str | None = None,
        entity_type: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[GraphNode]:
        """Return a page of nodes, optionally filtered."""

    @abstractmethod
    async def list_edges(
        self,
        *,
        repository_id: str | None = None,
        relationship: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[GraphEdge]:
        """Return a page of edges, optionally filtered."""

    @abstractmethod
    async def node_count(self, repository_id: str | None = None) -> int:
        """Return the total node count, optionally scoped to a repository."""

    # ── Health ────────────────────────────────────────────────────────────────

    @abstractmethod
    async def is_available(self) -> bool:
        """Return True if the backing store is reachable."""
