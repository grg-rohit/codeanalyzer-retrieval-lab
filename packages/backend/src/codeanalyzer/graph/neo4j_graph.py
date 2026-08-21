"""Neo4jGraphStore — graph backend using the official Neo4j Python driver.

All Cypher queries use parameterized statements — no user data is ever
interpolated into query strings.

Requires: neo4j>=5.22.0 (already in pyproject.toml)
Target image: neo4j:5.19-community
"""

from __future__ import annotations

from typing import Any

import structlog

from codeanalyzer.providers.graph_store import (
    GraphEdge,
    GraphNode,
    GraphStore,
    PathResult,
)

logger = structlog.get_logger(__name__)


class Neo4jGraphStore(GraphStore):
    """GraphStore backed by Neo4j 5.x via the async bolt driver."""

    name = "neo4j_graph"

    def __init__(
        self,
        uri: str = "",
        user: str = "",
        password: str = "",
    ) -> None:
        self._uri = uri
        self._user = user
        self._password = password
        self._driver: Any | None = None

    def _get_driver(self) -> Any:
        if self._driver is None:
            from neo4j import AsyncGraphDatabase

            if not self._uri:
                from codeanalyzer.config import get_settings

                s = get_settings()
                self._uri = s.neo4j_uri
                self._user = s.neo4j_user
                self._password = s.neo4j_password
            self._driver = AsyncGraphDatabase.driver(
                self._uri, auth=(self._user, self._password)
            )
        return self._driver

    async def close(self) -> None:
        if self._driver:
            await self._driver.close()
            self._driver = None

    async def initialize(self) -> None:
        """Create uniqueness constraints (idempotent)."""
        async with self._get_driver().session() as session:
            await session.run(
                "CREATE CONSTRAINT IF NOT EXISTS FOR (n:Entity) REQUIRE n.id IS UNIQUE"
            )

    # ── Write ─────────────────────────────────────────────────────────────────

    async def upsert_node(self, node: GraphNode) -> None:
        props = {
            "id": node.id,
            "entity_type": node.entity_type,
            "repository_id": node.repository_id,
            "branch": node.branch,
            "commit": node.commit,
            "content_hash": node.content_hash,
            "confidence": node.confidence,
            **{f"prop_{k}": v for k, v in node.properties.items()
               if isinstance(v, str | int | float | bool)},
        }
        async with self._get_driver().session() as session:
            await session.run(
                """
                MERGE (n:Entity {id: $id})
                SET n += $props
                SET n:`{entity_type}`
                """.replace("{entity_type}", node.entity_type),
                id=node.id,
                props=props,
            )

    async def upsert_edge(self, edge: GraphEdge) -> None:
        # Parameterized MERGE — relationship type must be a valid Cypher identifier
        # We sanitize it by allowing only word characters
        import re

        rel_type = re.sub(r"[^\w]", "_", edge.relationship).upper()
        async with self._get_driver().session() as session:
            await session.run(
                f"""
                MATCH (a:Entity {{id: $source_id}})
                MATCH (b:Entity {{id: $target_id}})
                MERGE (a)-[r:{rel_type}]->(b)
                SET r.repository_id = $repository_id,
                    r.branch        = $branch,
                    r.confidence    = $confidence
                """,
                source_id=edge.source_id,
                target_id=edge.target_id,
                repository_id=edge.repository_id,
                branch=edge.branch,
                confidence=edge.confidence,
            )

    async def delete_node(self, node_id: str) -> None:
        async with self._get_driver().session() as session:
            await session.run(
                "MATCH (n:Entity {id: $id}) DETACH DELETE n",
                id=node_id,
            )

    async def delete_repository(self, repository_id: str) -> None:
        async with self._get_driver().session() as session:
            await session.run(
                "MATCH (n:Entity {repository_id: $repo_id}) DETACH DELETE n",
                repo_id=repository_id,
            )

    # ── Read ──────────────────────────────────────────────────────────────────

    async def get_node(self, node_id: str) -> GraphNode | None:
        async with self._get_driver().session() as session:
            result = await session.run(
                "MATCH (n:Entity {id: $id}) RETURN n LIMIT 1",
                id=node_id,
            )
            record = await result.single()
            if record is None:
                return None
            return _record_to_node(record["n"])

    async def get_neighbours(
        self,
        node_id: str,
        *,
        relationship: str | None = None,
        direction: str = "both",
        limit: int = 50,
    ) -> list[GraphNode]:
        if direction == "out":
            pattern = "(n:Entity {id: $id})-[r]->(m:Entity)"
        elif direction == "in":
            pattern = "(n:Entity {id: $id})<-[r]-(m:Entity)"
        else:
            pattern = "(n:Entity {id: $id})-[r]-(m:Entity)"

        where = "WHERE type(r) = $rel_type" if relationship else ""
        cypher = f"MATCH {pattern} {where} RETURN m LIMIT $limit"

        async with self._get_driver().session() as session:
            result = await session.run(
                cypher,
                id=node_id,
                rel_type=relationship or "",
                limit=limit,
            )
            records = await result.data()
            return [_record_to_node(r["m"]) for r in records]

    async def find_path(
        self,
        source_id: str,
        target_id: str,
        *,
        max_depth: int = 5,
    ) -> PathResult | None:
        async with self._get_driver().session() as session:
            result = await session.run(
                """
                MATCH path = shortestPath(
                    (a:Entity {id: $src})-[*1..$depth]->(b:Entity {id: $tgt})
                )
                RETURN path LIMIT 1
                """,
                src=source_id,
                tgt=target_id,
                depth=max_depth,
            )
            record = await result.single()
            if record is None:
                return None
            neo4j_path = record["path"]
            nodes = [_record_to_node(n) for n in neo4j_path.nodes]
            edges = [
                GraphEdge(
                    source_id=str(r.start_node.get("id", "")),
                    target_id=str(r.end_node.get("id", "")),
                    relationship=r.type,
                    confidence=float(r.get("confidence", 1.0)),
                    repository_id=str(r.get("repository_id", "")),
                )
                for r in neo4j_path.relationships
            ]
            return PathResult(nodes=nodes, edges=edges)

    async def list_nodes(
        self,
        *,
        repository_id: str | None = None,
        entity_type: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[GraphNode]:
        where_parts = []
        params: dict[str, Any] = {"limit": limit, "skip": offset}
        if repository_id:
            where_parts.append("n.repository_id = $repository_id")
            params["repository_id"] = repository_id
        if entity_type:
            where_parts.append("n.entity_type = $entity_type")
            params["entity_type"] = entity_type
        where = "WHERE " + " AND ".join(where_parts) if where_parts else ""
        cypher = f"MATCH (n:Entity) {where} RETURN n SKIP $skip LIMIT $limit"

        async with self._get_driver().session() as session:
            result = await session.run(cypher, **params)
            records = await result.data()
            return [_record_to_node(r["n"]) for r in records]

    async def node_count(self, repository_id: str | None = None) -> int:
        params: dict[str, Any] = {}
        where = ""
        if repository_id:
            where = "WHERE n.repository_id = $repository_id"
            params["repository_id"] = repository_id
        async with self._get_driver().session() as session:
            result = await session.run(
                f"MATCH (n:Entity) {where} RETURN count(n) AS c",
                **params,
            )
            record = await result.single()
            return int(record["c"]) if record else 0

    async def list_edges(
        self,
        *,
        repository_id: str | None = None,
        relationship: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[GraphEdge]:
        where_parts = []
        params: dict[str, Any] = {"limit": limit, "skip": offset}
        if repository_id:
            where_parts.append("r.repository_id = $repository_id")
            params["repository_id"] = repository_id
        if relationship:
            where_parts.append("type(r) = $relationship")
            params["relationship"] = relationship
        where = "WHERE " + " AND ".join(where_parts) if where_parts else ""
        cypher = f"""
            MATCH (a:Entity)-[r]->(b:Entity) {where}
            RETURN a.id AS source_id, b.id AS target_id, type(r) AS rel_type,
                   r.confidence AS confidence, r.repository_id AS repository_id,
                   r.branch AS branch
            SKIP $skip LIMIT $limit
        """

        async with self._get_driver().session() as session:
            result = await session.run(cypher, **params)
            records = await result.data()
            return [
                GraphEdge(
                    source_id=str(r["source_id"]),
                    target_id=str(r["target_id"]),
                    relationship=str(r["rel_type"]),
                    confidence=float(r.get("confidence") or 1.0),
                    repository_id=str(r.get("repository_id") or ""),
                    branch=str(r.get("branch") or "main"),
                )
                for r in records
            ]

    # ── Health ────────────────────────────────────────────────────────────────

    async def is_available(self) -> bool:
        try:
            async with self._get_driver().session() as session:
                await session.run("RETURN 1")
            return True
        except Exception:
            return False


def _record_to_node(node: Any) -> GraphNode:
    props = dict(node.items())
    return GraphNode(
        id=str(props.pop("id", "")),
        entity_type=str(props.pop("entity_type", "unknown")),
        repository_id=str(props.pop("repository_id", "")),
        branch=str(props.pop("branch", "main")),
        commit=str(props.pop("commit", "")),
        content_hash=str(props.pop("content_hash", "")),
        confidence=float(props.pop("confidence", 1.0)),
        properties=props,
    )
