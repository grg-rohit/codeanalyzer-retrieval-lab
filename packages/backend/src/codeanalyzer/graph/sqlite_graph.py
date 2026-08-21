"""SQLiteGraphStore — lightweight graph backend using two SQLite tables.

Tables:
  graph_nodes (id, entity_type, repository_id, branch, properties JSON, confidence, created_at)
  graph_edges (id, source_id, target_id, relationship, repository_id, branch,
               properties JSON, confidence, created_at)

All writes are upserts.  No raw user input ever reaches a SQL string —
all values are passed as bound parameters.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import DateTime, Float, Index, String, Text, delete, func, select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from codeanalyzer.providers.graph_store import (
    GraphEdge,
    GraphNode,
    GraphStore,
    PathResult,
)

# ── ORM models ────────────────────────────────────────────────────────────────

class _GraphBase(DeclarativeBase):
    pass


class _NodeRow(_GraphBase):
    __tablename__ = "graph_nodes"

    id: Mapped[str] = mapped_column(String(255), primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    repository_id: Mapped[str] = mapped_column(String(255), nullable=False)
    branch: Mapped[str] = mapped_column(String(255), default="main")
    commit: Mapped[str] = mapped_column(String(64), default="")
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    properties: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("ix_graph_nodes_repo", "repository_id"),
        Index("ix_graph_nodes_type", "entity_type"),
    )


class _EdgeRow(_GraphBase):
    __tablename__ = "graph_edges"

    id: Mapped[str] = mapped_column(String(255), primary_key=True)
    source_id: Mapped[str] = mapped_column(String(255), nullable=False)
    target_id: Mapped[str] = mapped_column(String(255), nullable=False)
    relationship: Mapped[str] = mapped_column(String(64), nullable=False)
    repository_id: Mapped[str] = mapped_column(String(255), nullable=False)
    branch: Mapped[str] = mapped_column(String(255), default="main")
    properties: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("ix_graph_edges_source", "source_id"),
        Index("ix_graph_edges_target", "target_id"),
        Index("ix_graph_edges_repo", "repository_id"),
        Index("ix_graph_edges_rel", "relationship"),
    )


# ── Helpers ───────────────────────────────────────────────────────────────────

def _edge_id(source_id: str, target_id: str, relationship: str) -> str:
    key = f"{source_id}::{target_id}::{relationship}"
    return "edge-" + hashlib.sha256(key.encode()).hexdigest()[:24]


def _node_to_graphnode(row: _NodeRow) -> GraphNode:
    props = json.loads(row.properties) if row.properties else {}
    return GraphNode(
        id=row.id,
        entity_type=row.entity_type,
        properties=props,
        repository_id=row.repository_id,
        branch=row.branch,
        commit=row.commit,
        content_hash=row.content_hash,
        confidence=row.confidence,
    )


def _edge_to_graphedge(row: _EdgeRow) -> GraphEdge:
    props = json.loads(row.properties) if row.properties else {}
    return GraphEdge(
        source_id=row.source_id,
        target_id=row.target_id,
        relationship=row.relationship,
        properties=props,
        repository_id=row.repository_id,
        confidence=row.confidence,
    )


# ── Store implementation ──────────────────────────────────────────────────────

class SQLiteGraphStore(GraphStore):
    """GraphStore backed by SQLite (aiosqlite + SQLAlchemy async).

    Each store instance manages its own engine so tests can use isolated
    in-memory or temp-file databases.
    """

    name = "sqlite_graph"

    def __init__(self, db_path: str = "") -> None:
        """
        Args:
            db_path: Filesystem path for the SQLite file.
                     Defaults to the path from application settings.
        """
        self._db_path = db_path
        self._engine: AsyncEngine | None = None
        self._factory: async_sessionmaker[AsyncSession] | None = None

    def _get_engine(self) -> AsyncEngine:
        if self._engine is None:
            if not self._db_path:
                from codeanalyzer.config import get_settings
                base = Path(get_settings().sqlite_path).parent
                db_path = str(base / "graph.db")
            else:
                db_path = self._db_path
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
            self._engine = create_async_engine(
                f"sqlite+aiosqlite:///{db_path}",
                echo=False,
                connect_args={"check_same_thread": False},
            )
        return self._engine

    def _get_factory(self) -> async_sessionmaker[AsyncSession]:
        if self._factory is None:
            self._factory = async_sessionmaker(
                bind=self._get_engine(),
                expire_on_commit=False,
                autoflush=False,
            )
        return self._factory

    async def initialize(self) -> None:
        """Create tables if they do not exist."""
        async with self._get_engine().begin() as conn:
            await conn.run_sync(_GraphBase.metadata.create_all)

    async def close(self) -> None:
        if self._engine:
            await self._engine.dispose()
            self._engine = None
            self._factory = None

    # ── Write ─────────────────────────────────────────────────────────────────

    async def upsert_node(self, node: GraphNode) -> None:
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert

        row_data = {
            "id": node.id,
            "entity_type": node.entity_type,
            "repository_id": node.repository_id,
            "branch": node.branch,
            "commit": node.commit,
            "content_hash": node.content_hash,
            "properties": json.dumps(node.properties) if node.properties else None,
            "confidence": node.confidence,
        }
        async with self._get_factory()() as session:
            stmt = (
                sqlite_insert(_NodeRow)
                .values(**row_data)
                .on_conflict_do_update(
                    index_elements=["id"],
                    set_={k: v for k, v in row_data.items() if k != "id"},
                )
            )
            await session.execute(stmt)
            await session.commit()

    async def upsert_edge(self, edge: GraphEdge) -> None:
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert

        edge_id = _edge_id(edge.source_id, edge.target_id, edge.relationship)
        row_data = {
            "id": edge_id,
            "source_id": edge.source_id,
            "target_id": edge.target_id,
            "relationship": edge.relationship,
            "repository_id": edge.repository_id,
            "branch": edge.branch,
            "properties": json.dumps(edge.properties) if edge.properties else None,
            "confidence": edge.confidence,
        }
        async with self._get_factory()() as session:
            stmt = (
                sqlite_insert(_EdgeRow)
                .values(**row_data)
                .on_conflict_do_update(
                    index_elements=["id"],
                    set_={k: v for k, v in row_data.items() if k != "id"},
                )
            )
            await session.execute(stmt)
            await session.commit()

    async def delete_node(self, node_id: str) -> None:
        async with self._get_factory()() as session:
            await session.execute(delete(_NodeRow).where(_NodeRow.id == node_id))
            await session.execute(
                delete(_EdgeRow).where(
                    (_EdgeRow.source_id == node_id) | (_EdgeRow.target_id == node_id)
                )
            )
            await session.commit()

    async def delete_repository(self, repository_id: str) -> None:
        async with self._get_factory()() as session:
            await session.execute(
                delete(_NodeRow).where(_NodeRow.repository_id == repository_id)
            )
            await session.execute(
                delete(_EdgeRow).where(_EdgeRow.repository_id == repository_id)
            )
            await session.commit()

    # ── Read ──────────────────────────────────────────────────────────────────

    async def get_node(self, node_id: str) -> GraphNode | None:
        async with self._get_factory()() as session:
            row = await session.get(_NodeRow, node_id)
            return _node_to_graphnode(row) if row else None

    async def get_neighbours(
        self,
        node_id: str,
        *,
        relationship: str | None = None,
        direction: str = "both",
        limit: int = 50,
    ) -> list[GraphNode]:
        async with self._get_factory()() as session:
            if direction == "out":
                edge_q: Any = select(_EdgeRow).where(_EdgeRow.source_id == node_id)
            elif direction == "in":
                edge_q = select(_EdgeRow).where(_EdgeRow.target_id == node_id)
            else:
                from sqlalchemy import or_
                edge_q = select(_EdgeRow).where(
                    or_(_EdgeRow.source_id == node_id, _EdgeRow.target_id == node_id)
                )
            if relationship:
                edge_q = edge_q.where(_EdgeRow.relationship == relationship)
            edge_q = edge_q.limit(limit)
            edges = (await session.execute(edge_q)).scalars().all()

            neighbour_ids: set[str] = set()
            for e in edges:
                if e.source_id != node_id:
                    neighbour_ids.add(e.source_id)
                if e.target_id != node_id:
                    neighbour_ids.add(e.target_id)

            if not neighbour_ids:
                return []
            node_q = select(_NodeRow).where(_NodeRow.id.in_(list(neighbour_ids)))
            nodes = (await session.execute(node_q)).scalars().all()
            return [_node_to_graphnode(n) for n in nodes]

    async def find_path(
        self,
        source_id: str,
        target_id: str,
        *,
        max_depth: int = 5,
    ) -> PathResult | None:
        """BFS shortest-path search — suitable for small-medium graphs."""
        from collections import deque

        if source_id == target_id:
            node = await self.get_node(source_id)
            return PathResult(nodes=[node] if node else [], edges=[]) if node else None

        async with self._get_factory()() as session:
            visited: set[str] = set()
            # (current_id, path_node_ids, path_edges)
            queue: deque[tuple[str, list[str], list[GraphEdge]]] = deque(
                [(source_id, [source_id], [])]
            )
            while queue:
                current, path_nodes, path_edges = queue.popleft()
                if current in visited:
                    continue
                visited.add(current)
                if len(path_nodes) > max_depth + 1:
                    continue

                edge_q = select(_EdgeRow).where(_EdgeRow.source_id == current)
                edges = (await session.execute(edge_q)).scalars().all()
                for edge_row in edges:
                    nxt = edge_row.target_id
                    ge = _edge_to_graphedge(edge_row)
                    new_path = path_nodes + [nxt]
                    new_edges = path_edges + [ge]
                    if nxt == target_id:
                        # Fetch nodes for the path
                        node_rows = (
                            await session.execute(
                                select(_NodeRow).where(_NodeRow.id.in_(new_path))
                            )
                        ).scalars().all()
                        node_map = {r.id: _node_to_graphnode(r) for r in node_rows}
                        ordered_nodes = [node_map[n] for n in new_path if n in node_map]
                        return PathResult(nodes=ordered_nodes, edges=new_edges)
                    if nxt not in visited:
                        queue.append((nxt, new_path, new_edges))
        return None

    async def list_nodes(
        self,
        *,
        repository_id: str | None = None,
        entity_type: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[GraphNode]:
        async with self._get_factory()() as session:
            q: Any = select(_NodeRow)
            if repository_id:
                q = q.where(_NodeRow.repository_id == repository_id)
            if entity_type:
                q = q.where(_NodeRow.entity_type == entity_type)
            q = q.limit(limit).offset(offset)
            rows = (await session.execute(q)).scalars().all()
            return [_node_to_graphnode(r) for r in rows]

    async def list_edges(
        self,
        *,
        repository_id: str | None = None,
        relationship: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[GraphEdge]:
        async with self._get_factory()() as session:
            q: Any = select(_EdgeRow)
            if repository_id:
                q = q.where(_EdgeRow.repository_id == repository_id)
            if relationship:
                q = q.where(_EdgeRow.relationship == relationship)
            q = q.limit(limit).offset(offset)
            rows = (await session.execute(q)).scalars().all()
            return [_edge_to_graphedge(r) for r in rows]

    async def node_count(self, repository_id: str | None = None) -> int:
        from sqlalchemy import func as sa_func

        async with self._get_factory()() as session:
            q = select(sa_func.count()).select_from(_NodeRow)
            if repository_id:
                q = q.where(_NodeRow.repository_id == repository_id)
            result = await session.execute(q)
            return result.scalar_one()

    async def edge_count(self, repository_id: str | None = None) -> int:
        from sqlalchemy import func as sa_func

        async with self._get_factory()() as session:
            q = select(sa_func.count()).select_from(_EdgeRow)
            if repository_id:
                q = q.where(_EdgeRow.repository_id == repository_id)
            result = await session.execute(q)
            return result.scalar_one()

    # ── Health ────────────────────────────────────────────────────────────────

    async def is_available(self) -> bool:
        try:
            async with self._get_factory()() as session:
                await session.execute(text("SELECT 1"))
            return True
        except Exception:
            return False
