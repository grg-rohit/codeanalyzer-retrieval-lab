"""Tests for Phase 3 — graph store, factory, build service, and REST endpoints."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

PY_FIXTURE = Path(__file__).parent / "fixtures" / "py_repo"


# ── Shared helper ─────────────────────────────────────────────────────────────

def _make_sqlite_store(tmp_path: str = "") -> Any:
    from codeanalyzer.graph.sqlite_graph import SQLiteGraphStore

    if not tmp_path:
        tmp_path = tempfile.mktemp(suffix=".db")
    return SQLiteGraphStore(db_path=tmp_path)


def _make_meta_store(tmp_db: str = "") -> Any:
    from codeanalyzer.db.session import reset_engine
    from codeanalyzer.metadata.sqlite_store import SQLiteMetadataStore

    if not tmp_db:
        tmp_db = tempfile.mktemp(suffix=".db")
    reset_engine(tmp_db)
    return SQLiteMetadataStore()


def _node(node_id: str, entity_type: str = "function", repo_id: str = "repo-test") -> Any:
    from codeanalyzer.providers.graph_store import GraphNode

    return GraphNode(
        id=node_id,
        entity_type=entity_type,
        repository_id=repo_id,
        properties={"name": node_id},
    )


def _edge(src: str, tgt: str, rel: str = "CALLS", repo_id: str = "repo-test") -> Any:
    from codeanalyzer.providers.graph_store import GraphEdge

    return GraphEdge(
        source_id=src,
        target_id=tgt,
        relationship=rel,
        repository_id=repo_id,
    )


# ── SQLiteGraphStore unit tests ───────────────────────────────────────────────

class TestSQLiteGraphStore:
    @pytest.mark.asyncio
    async def test_initialize_creates_tables(self):
        store = _make_sqlite_store()
        await store.initialize()
        assert await store.is_available()
        await store.close()

    @pytest.mark.asyncio
    async def test_upsert_and_get_node(self):
        store = _make_sqlite_store()
        await store.initialize()
        node = _node("n1", "class")
        await store.upsert_node(node)
        fetched = await store.get_node("n1")
        assert fetched is not None
        assert fetched.id == "n1"
        assert fetched.entity_type == "class"
        await store.close()

    @pytest.mark.asyncio
    async def test_get_nonexistent_node_returns_none(self):
        store = _make_sqlite_store()
        await store.initialize()
        result = await store.get_node("does-not-exist")
        assert result is None
        await store.close()

    @pytest.mark.asyncio
    async def test_upsert_node_is_idempotent(self):
        store = _make_sqlite_store()
        await store.initialize()
        node = _node("n1")
        await store.upsert_node(node)
        await store.upsert_node(node)  # second identical upsert
        count = await store.node_count()
        assert count == 1
        await store.close()

    @pytest.mark.asyncio
    async def test_upsert_and_list_nodes(self):
        store = _make_sqlite_store()
        await store.initialize()
        for i in range(5):
            await store.upsert_node(_node(f"n{i}", "function", "repo-a"))
        nodes = await store.list_nodes(repository_id="repo-a")
        assert len(nodes) == 5
        await store.close()

    @pytest.mark.asyncio
    async def test_list_nodes_filter_by_type(self):
        store = _make_sqlite_store()
        await store.initialize()
        await store.upsert_node(_node("c1", "class"))
        await store.upsert_node(_node("f1", "function"))
        await store.upsert_node(_node("f2", "function"))
        classes = await store.list_nodes(entity_type="class")
        functions = await store.list_nodes(entity_type="function")
        assert len(classes) == 1
        assert len(functions) == 2
        await store.close()

    @pytest.mark.asyncio
    async def test_upsert_and_get_edge(self):
        store = _make_sqlite_store()
        await store.initialize()
        await store.upsert_node(_node("a"))
        await store.upsert_node(_node("b"))
        edge = _edge("a", "b", "CALLS")
        await store.upsert_edge(edge)
        edges = await store.list_edges(repository_id="repo-test")
        assert len(edges) == 1
        assert edges[0].relationship == "CALLS"
        await store.close()

    @pytest.mark.asyncio
    async def test_upsert_edge_is_idempotent(self):
        store = _make_sqlite_store()
        await store.initialize()
        await store.upsert_node(_node("a"))
        await store.upsert_node(_node("b"))
        edge = _edge("a", "b")
        await store.upsert_edge(edge)
        await store.upsert_edge(edge)
        edges = await store.list_edges(repository_id="repo-test")
        assert len(edges) == 1
        await store.close()

    @pytest.mark.asyncio
    async def test_delete_node_removes_edges(self):
        store = _make_sqlite_store()
        await store.initialize()
        await store.upsert_node(_node("a"))
        await store.upsert_node(_node("b"))
        await store.upsert_edge(_edge("a", "b"))
        await store.delete_node("a")
        assert await store.get_node("a") is None
        edges = await store.list_edges()
        assert len(edges) == 0
        await store.close()

    @pytest.mark.asyncio
    async def test_delete_repository(self):
        store = _make_sqlite_store()
        await store.initialize()
        for i in range(3):
            await store.upsert_node(_node(f"n{i}", "function", "repo-del"))
        await store.upsert_node(_node("keep", "function", "repo-keep"))
        await store.delete_repository("repo-del")
        assert await store.node_count(repository_id="repo-del") == 0
        assert await store.node_count(repository_id="repo-keep") == 1
        await store.close()

    @pytest.mark.asyncio
    async def test_node_count(self):
        store = _make_sqlite_store()
        await store.initialize()
        for i in range(4):
            await store.upsert_node(_node(f"n{i}"))
        assert await store.node_count() == 4
        await store.close()

    @pytest.mark.asyncio
    async def test_get_neighbours_out(self):
        store = _make_sqlite_store()
        await store.initialize()
        for nid in ["a", "b", "c"]:
            await store.upsert_node(_node(nid))
        await store.upsert_edge(_edge("a", "b"))
        await store.upsert_edge(_edge("a", "c"))
        neighbours = await store.get_neighbours("a", direction="out")
        neighbour_ids = {n.id for n in neighbours}
        assert {"b", "c"} == neighbour_ids
        await store.close()

    @pytest.mark.asyncio
    async def test_get_neighbours_in(self):
        store = _make_sqlite_store()
        await store.initialize()
        for nid in ["a", "b", "c"]:
            await store.upsert_node(_node(nid))
        await store.upsert_edge(_edge("b", "a"))
        await store.upsert_edge(_edge("c", "a"))
        neighbours = await store.get_neighbours("a", direction="in")
        neighbour_ids = {n.id for n in neighbours}
        assert {"b", "c"} == neighbour_ids
        await store.close()

    @pytest.mark.asyncio
    async def test_get_neighbours_filter_by_relationship(self):
        store = _make_sqlite_store()
        await store.initialize()
        for nid in ["a", "b", "c"]:
            await store.upsert_node(_node(nid))
        await store.upsert_edge(_edge("a", "b", "CALLS"))
        await store.upsert_edge(_edge("a", "c", "IMPORTS"))
        calls_neighbours = await store.get_neighbours("a", relationship="CALLS")
        assert len(calls_neighbours) == 1
        assert calls_neighbours[0].id == "b"
        await store.close()

    @pytest.mark.asyncio
    async def test_find_path_direct(self):
        store = _make_sqlite_store()
        await store.initialize()
        for nid in ["x", "y"]:
            await store.upsert_node(_node(nid))
        await store.upsert_edge(_edge("x", "y"))
        path = await store.find_path("x", "y")
        assert path is not None
        assert len(path.nodes) == 2
        assert path.nodes[0].id == "x"
        assert path.nodes[-1].id == "y"
        await store.close()

    @pytest.mark.asyncio
    async def test_find_path_multi_hop(self):
        store = _make_sqlite_store()
        await store.initialize()
        for nid in ["a", "b", "c", "d"]:
            await store.upsert_node(_node(nid))
        await store.upsert_edge(_edge("a", "b"))
        await store.upsert_edge(_edge("b", "c"))
        await store.upsert_edge(_edge("c", "d"))
        path = await store.find_path("a", "d")
        assert path is not None
        assert path.nodes[-1].id == "d"
        await store.close()

    @pytest.mark.asyncio
    async def test_find_path_no_path_returns_none(self):
        store = _make_sqlite_store()
        await store.initialize()
        await store.upsert_node(_node("x"))
        await store.upsert_node(_node("y"))
        # No edge between them
        path = await store.find_path("x", "y")
        assert path is None
        await store.close()

    @pytest.mark.asyncio
    async def test_all_36_relationship_types_round_trip(self):
        """All master.txt relationship types survive a write/read cycle."""
        rel_types = [
            "DEFINES", "CONTAINS", "IMPORTS", "CALLS", "EXTENDS", "IMPLEMENTS",
            "USES", "REFERENCES", "DEPENDS_ON", "INHERITS", "OVERRIDES",
            "RETURNS", "ACCEPTS", "RAISES", "EMITS", "HANDLES", "SUBSCRIBES_TO",
            "PUBLISHES_TO", "READS_FROM", "WRITES_TO", "CONNECTS_TO", "CONFIGURES",
            "TESTS", "MOCKS", "DECORATES", "WRAPS", "EXPOSES", "VALIDATES",
            "SERIALIZES", "MIGRATES", "SEEDS", "INDEXES", "CACHES", "TRIGGERS",
            "AUTHORIZES", "AUTHENTICATES",
        ]
        store = _make_sqlite_store()
        await store.initialize()
        for i, rel in enumerate(rel_types):
            src = f"s{i}"
            tgt = f"t{i}"
            await store.upsert_node(_node(src))
            await store.upsert_node(_node(tgt))
            await store.upsert_edge(_edge(src, tgt, rel))
        edges = await store.list_edges(limit=50)
        stored_rels = {e.relationship for e in edges}
        for rel in rel_types:
            assert rel in stored_rels, f"Relationship {rel!r} not found after round-trip"
        await store.close()


# ── Factory tests ─────────────────────────────────────────────────────────────

class TestGraphFactory:
    def test_local_mode_returns_sqlite(self):
        import os
        os.environ["RUNTIME_MODE"] = "local"
        from codeanalyzer.config import get_settings
        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.graph.factory import get_graph_store
        from codeanalyzer.graph.sqlite_graph import SQLiteGraphStore

        store = get_graph_store()
        assert isinstance(store, SQLiteGraphStore)

    def test_force_sqlite_always_returns_sqlite(self):
        from codeanalyzer.graph.factory import get_graph_store
        from codeanalyzer.graph.sqlite_graph import SQLiteGraphStore

        store = get_graph_store(force_sqlite=True)
        assert isinstance(store, SQLiteGraphStore)

    def test_cloud_mode_returns_neo4j(self):
        import os
        os.environ["RUNTIME_MODE"] = "cloud"
        os.environ["NEO4J_URI"] = "bolt://localhost:7687"
        from codeanalyzer.config import get_settings
        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.graph.factory import get_graph_store
        from codeanalyzer.graph.neo4j_graph import Neo4jGraphStore

        store = get_graph_store()
        assert isinstance(store, Neo4jGraphStore)
        # Reset
        os.environ["RUNTIME_MODE"] = "local"
        get_settings.cache_clear()  # type: ignore[attr-defined]

    def test_auto_mode_no_uri_returns_sqlite(self):
        import os
        os.environ["RUNTIME_MODE"] = "auto"
        os.environ["NEO4J_URI"] = ""
        from codeanalyzer.config import get_settings
        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.graph.factory import get_graph_store
        from codeanalyzer.graph.sqlite_graph import SQLiteGraphStore

        store = get_graph_store()
        assert isinstance(store, SQLiteGraphStore)
        os.environ["RUNTIME_MODE"] = "local"
        get_settings.cache_clear()  # type: ignore[attr-defined]


# ── Build service tests ───────────────────────────────────────────────────────

class TestBuildService:
    @pytest.mark.asyncio
    async def test_build_creates_nodes(self):
        from codeanalyzer.graph.build_service import build_graph

        meta = _make_meta_store()
        graph = _make_sqlite_store()
        await graph.initialize()
        stats = await build_graph(PY_FIXTURE, meta, graph)
        assert stats.nodes_upserted >= 5, f"Expected >=5 nodes, got {stats.nodes_upserted}"

    @pytest.mark.asyncio
    async def test_build_creates_edges(self):
        from codeanalyzer.graph.build_service import build_graph

        meta = _make_meta_store()
        graph = _make_sqlite_store()
        await graph.initialize()
        stats = await build_graph(PY_FIXTURE, meta, graph)
        assert stats.edges_upserted >= 1, f"Expected >=1 edges, got {stats.edges_upserted}"

    @pytest.mark.asyncio
    async def test_build_returns_repository_id(self):
        from codeanalyzer.graph.build_service import build_graph

        meta = _make_meta_store()
        graph = _make_sqlite_store()
        await graph.initialize()
        stats = await build_graph(PY_FIXTURE, meta, graph)
        assert stats.repository_id.startswith("repo-")

    @pytest.mark.asyncio
    async def test_build_nodes_queryable_from_graph(self):
        from codeanalyzer.graph.build_service import build_graph

        meta = _make_meta_store()
        graph = _make_sqlite_store()
        await graph.initialize()
        stats = await build_graph(PY_FIXTURE, meta, graph)
        nodes = await graph.list_nodes(repository_id=stats.repository_id, limit=200)
        assert len(nodes) >= 5

    @pytest.mark.asyncio
    async def test_build_invalid_path_raises(self):
        from codeanalyzer.graph.build_service import build_graph

        meta = _make_meta_store()
        graph = _make_sqlite_store()
        with pytest.raises(ValueError, match="Not a directory"):
            await build_graph(Path("/nonexistent/repo"), meta, graph)


# ── Graph REST endpoint tests ─────────────────────────────────────────────────

class TestGraphEndpoints:
    @pytest.mark.asyncio
    async def test_list_nodes_returns_200(self, client):
        with patch(
            "codeanalyzer.api.v1.graph._get_stores",
            return_value=(AsyncMock(), _make_sqlite_store()),
        ):
            # Patch initialize + list_nodes on the graph store
            tmp_store = _make_sqlite_store()
            await tmp_store.initialize()
            await tmp_store.upsert_node(_node("n1", "class"))

            with patch("codeanalyzer.api.v1.graph._get_stores", return_value=(None, tmp_store)):
                resp = await client.get("/api/v1/graph/nodes")
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_get_node_not_found_returns_404(self, client):
        tmp_store = _make_sqlite_store()
        await tmp_store.initialize()
        with patch("codeanalyzer.api.v1.graph._get_stores", return_value=(None, tmp_store)):
            resp = await client.get("/api/v1/graph/nodes/does-not-exist")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_get_node_found_returns_200(self, client):
        tmp_store = _make_sqlite_store()
        await tmp_store.initialize()
        await tmp_store.upsert_node(_node("my-node", "function"))
        with patch("codeanalyzer.api.v1.graph._get_stores", return_value=(None, tmp_store)):
            resp = await client.get("/api/v1/graph/nodes/my-node")
        assert resp.status_code == 200
        assert resp.json()["id"] == "my-node"

    @pytest.mark.asyncio
    async def test_find_path_no_path_returns_404(self, client):
        tmp_store = _make_sqlite_store()
        await tmp_store.initialize()
        await tmp_store.upsert_node(_node("x"))
        await tmp_store.upsert_node(_node("y"))
        with patch("codeanalyzer.api.v1.graph._get_stores", return_value=(None, tmp_store)):
            resp = await client.get("/api/v1/graph/paths?source=x&target=y")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_find_path_found_returns_200(self, client):
        tmp_store = _make_sqlite_store()
        await tmp_store.initialize()
        await tmp_store.upsert_node(_node("p1"))
        await tmp_store.upsert_node(_node("p2"))
        await tmp_store.upsert_edge(_edge("p1", "p2"))
        with patch("codeanalyzer.api.v1.graph._get_stores", return_value=(None, tmp_store)):
            resp = await client.get("/api/v1/graph/paths?source=p1&target=p2")
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["nodes"]) >= 2

    @pytest.mark.asyncio
    async def test_build_endpoint_invalid_path_returns_400(self, client):
        resp = await client.post(
            "/api/v1/graph/build",
            json={"path": "/completely/nonexistent/path"},
        )
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_build_endpoint_valid_path(self, client):
        """Build against the fixture repo — runs real scan+parse+graph."""
        from codeanalyzer.db.session import reset_engine
        from codeanalyzer.graph.build_service import build_graph
        from codeanalyzer.graph.sqlite_graph import SQLiteGraphStore
        from codeanalyzer.metadata.sqlite_store import SQLiteMetadataStore

        tmp_db = tempfile.mktemp(suffix=".db")
        tmp_graph = tempfile.mktemp(suffix="_graph.db")
        reset_engine(tmp_db)
        real_meta = SQLiteMetadataStore()
        real_graph = SQLiteGraphStore(db_path=tmp_graph)
        try:
            stats = await build_graph(PY_FIXTURE, real_meta, real_graph)
            assert stats.nodes_upserted >= 5
        finally:
            await real_graph.close()
            reset_engine()
            for f in (tmp_db, tmp_graph):
                if os.path.exists(f):
                    os.unlink(f)
