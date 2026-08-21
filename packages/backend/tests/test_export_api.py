"""Tests for GET /api/v1/export — Phase 9."""

from __future__ import annotations

import tempfile
from unittest.mock import patch

import pytest
from httpx import AsyncClient

from codeanalyzer.graph.sqlite_graph import SQLiteGraphStore
from codeanalyzer.providers.graph_store import GraphEdge, GraphNode


def _make_store() -> SQLiteGraphStore:
    return SQLiteGraphStore(db_path=tempfile.mktemp(suffix=".db"))


async def _seed(store: SQLiteGraphStore) -> None:
    await store.initialize()
    await store.upsert_node(
        GraphNode(id="n1", entity_type="class", repository_id="repo-x", properties={"name": "Animal"})
    )
    await store.upsert_node(
        GraphNode(id="n2", entity_type="class", repository_id="repo-x", properties={"name": "Dog"})
    )
    await store.upsert_edge(
        GraphEdge(source_id="n2", target_id="n1", relationship="EXTENDS", repository_id="repo-x")
    )


@pytest.mark.asyncio
class TestExportEndpoint:
    async def test_unknown_repo_returns_404(self, client: AsyncClient) -> None:
        store = _make_store()
        await store.initialize()
        with patch("codeanalyzer.graph.factory.get_graph_store", return_value=store):
            resp = await client.get("/api/v1/export?repo=does-not-exist")
        assert resp.status_code == 404

    async def test_dot_format_returns_digraph(self, client: AsyncClient) -> None:
        store = _make_store()
        await _seed(store)
        with patch("codeanalyzer.graph.factory.get_graph_store", return_value=store):
            resp = await client.get("/api/v1/export?repo=repo-x&format=dot")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/vnd.graphviz")
        assert "digraph" in resp.text
        assert "Animal" in resp.text

    async def test_mermaid_flowchart_default(self, client: AsyncClient) -> None:
        store = _make_store()
        await _seed(store)
        with patch("codeanalyzer.graph.factory.get_graph_store", return_value=store):
            resp = await client.get("/api/v1/export?repo=repo-x&format=mermaid")
        assert resp.status_code == 200
        assert resp.text.startswith("flowchart")

    async def test_mermaid_class_diagram(self, client: AsyncClient) -> None:
        store = _make_store()
        await _seed(store)
        with patch("codeanalyzer.graph.factory.get_graph_store", return_value=store):
            resp = await client.get("/api/v1/export?repo=repo-x&format=mermaid&diagram=class")
        assert resp.status_code == 200
        assert resp.text.startswith("classDiagram")

    async def test_invalid_format_returns_422(self, client: AsyncClient) -> None:
        resp = await client.get("/api/v1/export?repo=repo-x&format=pdf")
        assert resp.status_code == 422

    @pytest.mark.integration
    async def test_png_format_returns_image(self, client: AsyncClient) -> None:
        """Requires the system `dot` binary — see test_export.py::TestGraphvizRender."""
        store = _make_store()
        await _seed(store)
        with patch("codeanalyzer.graph.factory.get_graph_store", return_value=store):
            resp = await client.get("/api/v1/export?repo=repo-x&format=png")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "image/png"
        assert resp.content[:8] == b"\x89PNG\r\n\x1a\n"
