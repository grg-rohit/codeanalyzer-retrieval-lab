"""Tests for export/graphviz_exporter.py and export/mermaid_exporter.py — Phase 9.

Acceptance criteria:
2. `codeanalyzer export --format png` produces a valid PNG file.
3. `codeanalyzer export --format mermaid` produces a parseable Mermaid block.
"""

from __future__ import annotations

import re

import pytest

from codeanalyzer.export.graphviz_exporter import build_dot_source, render_bytes
from codeanalyzer.export.mermaid_exporter import (
    export_class_diagram,
    export_er_diagram,
    export_flowchart,
)
from codeanalyzer.providers.graph_store import GraphEdge, GraphNode


def _node(id_: str, entity_type: str, name: str, **props) -> GraphNode:
    return GraphNode(id=id_, entity_type=entity_type, properties={"name": name, **props})


@pytest.fixture()
def sample_graph() -> tuple[list[GraphNode], list[GraphEdge]]:
    nodes = [
        _node("n1", "class", "Animal"),
        _node("n2", "class", "Dog"),
        _node("n3", "method", "speak"),
        _node("n4", "function", "main"),
    ]
    edges = [
        GraphEdge(source_id="n2", target_id="n1", relationship="EXTENDS"),
        GraphEdge(source_id="n2", target_id="n3", relationship="DEFINES"),
        GraphEdge(source_id="n4", target_id="n3", relationship="CALLS"),
    ]
    return nodes, edges


class TestGraphvizDotSource:
    def test_dot_source_contains_every_node_label(self, sample_graph) -> None:
        nodes, edges = sample_graph
        dot = build_dot_source(nodes, edges, title="Test Graph")
        assert "Animal" in dot
        assert "Dog" in dot
        assert "speak" in dot
        assert "main" in dot

    def test_dot_source_is_valid_digraph_syntax(self, sample_graph) -> None:
        nodes, edges = sample_graph
        dot = build_dot_source(nodes, edges)
        assert "digraph" in dot
        assert dot.count("{") == dot.count("}")

    def test_dot_source_contains_edge_labels(self, sample_graph) -> None:
        nodes, edges = sample_graph
        dot = build_dot_source(nodes, edges)
        assert "EXTENDS" in dot
        assert "CALLS" in dot

    def test_dangling_edges_are_skipped(self) -> None:
        nodes = [_node("n1", "class", "Solo")]
        edges = [GraphEdge(source_id="n1", target_id="does-not-exist", relationship="CALLS")]
        dot = build_dot_source(nodes, edges)
        assert "does-not-exist" not in dot

    def test_empty_graph_produces_valid_digraph(self) -> None:
        dot = build_dot_source([], [])
        assert "digraph" in dot


class TestGraphvizRender:
    """render_bytes() shells out to the system `dot` binary, which ships in
    the api Docker image (Dockerfile installs `graphviz` via apt-get) but is
    not assumed to exist on every dev machine running the test suite —
    marked integration so these two are skipped unless --run-integration
    is passed, consistent with this project's convention for tests needing
    a live external dependency (Postgres, Redis, Neo4j, ...).
    """

    @pytest.mark.integration
    def test_render_png_produces_valid_png_bytes(self, sample_graph) -> None:
        nodes, edges = sample_graph
        dot = build_dot_source(nodes, edges)
        png_bytes = render_bytes(dot, fmt="png")
        assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"  # PNG magic number
        assert len(png_bytes) > 100

    @pytest.mark.integration
    def test_render_svg_produces_valid_svg(self, sample_graph) -> None:
        nodes, edges = sample_graph
        dot = build_dot_source(nodes, edges)
        svg_bytes = render_bytes(dot, fmt="svg")
        assert b"<svg" in svg_bytes

    def test_unsupported_format_raises(self, sample_graph) -> None:
        nodes, edges = sample_graph
        dot = build_dot_source(nodes, edges)
        with pytest.raises(ValueError):
            render_bytes(dot, fmt="pdf")


class TestMermaidFlowchart:
    def test_contains_flowchart_header(self, sample_graph) -> None:
        nodes, edges = sample_graph
        mermaid = export_flowchart(nodes, edges)
        assert mermaid.startswith("flowchart")

    def test_contains_every_node_label(self, sample_graph) -> None:
        nodes, edges = sample_graph
        mermaid = export_flowchart(nodes, edges)
        for name in ("Animal", "Dog", "speak", "main"):
            assert name in mermaid

    def test_contains_edge_arrows_with_relationship_labels(self, sample_graph) -> None:
        nodes, edges = sample_graph
        mermaid = export_flowchart(nodes, edges)
        assert "-->|EXTENDS|" in mermaid
        assert "-->|CALLS|" in mermaid

    def test_node_ids_are_mermaid_safe(self) -> None:
        nodes = [_node("weird-id:with.chars", "class", "Foo")]
        mermaid = export_flowchart(nodes, [])
        # Every line referencing the node must use a sanitized identifier —
        # no colons, dots, or other Mermaid-unsafe characters in IDs.
        for line in mermaid.splitlines()[1:]:
            node_id_token = line.strip().split("[")[0].split(" ")[0]
            assert re.fullmatch(r"[A-Za-z0-9_]+", node_id_token)

    def test_dangling_edge_omitted(self) -> None:
        nodes = [_node("n1", "class", "Solo")]
        edges = [GraphEdge(source_id="n1", target_id="missing", relationship="CALLS")]
        mermaid = export_flowchart(nodes, edges)
        assert "missing" not in mermaid


class TestMermaidClassDiagram:
    def test_contains_class_diagram_header(self, sample_graph) -> None:
        nodes, edges = sample_graph
        mermaid = export_class_diagram(nodes, edges)
        assert mermaid.startswith("classDiagram")

    def test_classes_declared(self, sample_graph) -> None:
        nodes, edges = sample_graph
        mermaid = export_class_diagram(nodes, edges)
        assert "class Animal" in mermaid
        assert "class Dog" in mermaid

    def test_extends_rendered_as_inheritance_arrow(self, sample_graph) -> None:
        nodes, edges = sample_graph
        mermaid = export_class_diagram(nodes, edges)
        assert "<|--" in mermaid

    def test_method_attached_to_owning_class(self, sample_graph) -> None:
        nodes, edges = sample_graph
        mermaid = export_class_diagram(nodes, edges)
        assert "+speak()" in mermaid

    def test_interface_marked_with_stereotype(self) -> None:
        nodes = [_node("i1", "interface", "Speaker")]
        mermaid = export_class_diagram(nodes, [])
        assert "<<interface>>" in mermaid


class TestMermaidErDiagram:
    def test_no_tables_returns_stub_comment(self) -> None:
        mermaid = export_er_diagram([], [])
        assert mermaid.startswith("erDiagram")
        assert "No table entities" in mermaid

    def test_table_with_columns(self) -> None:
        nodes = [
            _node("t1", "table", "users"),
            _node("c1", "column", "id", data_type="integer"),
            _node("c2", "column", "email", data_type="varchar"),
        ]
        edges = [
            GraphEdge(source_id="t1", target_id="c1", relationship="CONTAINS"),
            GraphEdge(source_id="t1", target_id="c2", relationship="CONTAINS"),
        ]
        mermaid = export_er_diagram(nodes, edges)
        assert mermaid.startswith("erDiagram")
        assert "USERS" in mermaid
        assert "integer id" in mermaid
        assert "varchar email" in mermaid

    def test_relationship_between_two_tables(self) -> None:
        nodes = [_node("t1", "table", "orders"), _node("t2", "table", "users")]
        edges = [GraphEdge(source_id="t1", target_id="t2", relationship="REFERENCES")]
        mermaid = export_er_diagram(nodes, edges)
        assert "||--o{" in mermaid
        assert "ORDERS" in mermaid
        assert "USERS" in mermaid
