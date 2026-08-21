"""Graphviz (DOT) export — renders a code graph as DOT source, PNG, or SVG.

Building the DOT source (``build_dot_source``) never touches the filesystem
or shells out — it's pure string construction via the ``graphviz`` Python
package's ``Digraph`` builder, which only needs the system ``dot`` binary
when actually rendering to an image (``render_bytes``). The `dot` binary
ships in the api Docker image (see Dockerfile's `apt-get install graphviz`,
present since Phase 0) but is not assumed to exist on every machine this
code runs on, so DOT generation and image rendering are kept as separate,
independently testable functions.
"""

from __future__ import annotations

import graphviz

from codeanalyzer.providers.graph_store import GraphEdge, GraphNode

# Distinct fill colors per entity_type so a rendered graph is scannable at a
# glance. Falls back to a neutral gray for anything not listed.
_ENTITY_COLORS: dict[str, str] = {
    "class": "#e3f2fd",
    "interface": "#e8f5e9",
    "function": "#fff3e0",
    "method": "#fff8e1",
    "module": "#f3e5f5",
    "component": "#e0f7fa",
    "hook": "#e0f2f1",
    "endpoint": "#fce4ec",
    "service": "#ede7f6",
    "table": "#efebe9",
    "repository": "#eceff1",
    "file": "#f5f5f5",
}
_DEFAULT_COLOR = "#f5f5f5"

_ENTITY_SHAPES: dict[str, str] = {
    "class": "box",
    "interface": "box",
    "table": "cylinder",
    "endpoint": "hexagon",
    "repository": "folder",
}
_DEFAULT_SHAPE = "ellipse"


def _node_label(node: GraphNode) -> str:
    name = node.properties.get("name") or node.properties.get("qualified_name") or node.id
    return f"{name}\\n<{node.entity_type}>"


def build_dot_source(
    nodes: list[GraphNode],
    edges: list[GraphEdge],
    *,
    title: str = "CodeAnalyzer Graph",
) -> str:
    """Build DOT source for *nodes*/*edges*. Pure string construction — no
    filesystem or subprocess access.
    """
    dot = graphviz.Digraph(name=title.replace(" ", "_"), comment=title)
    dot.attr(rankdir="LR", fontname="Helvetica")
    dot.attr("node", fontname="Helvetica", style="filled")

    for node in nodes:
        dot.node(
            node.id,
            label=_node_label(node),
            shape=_ENTITY_SHAPES.get(node.entity_type, _DEFAULT_SHAPE),
            fillcolor=_ENTITY_COLORS.get(node.entity_type, _DEFAULT_COLOR),
        )

    node_ids = {n.id for n in nodes}
    for edge in edges:
        if edge.source_id not in node_ids or edge.target_id not in node_ids:
            continue  # skip dangling edges — every node in the DOT graph must exist
        dot.edge(edge.source_id, edge.target_id, label=edge.relationship, fontsize="10")

    source: str = dot.source
    return source


def render_bytes(dot_source: str, *, fmt: str = "png") -> bytes:
    """Render DOT source to *fmt* ("png" or "svg") bytes.

    Requires the system `dot` binary (present in the api Docker image).
    Raises graphviz.ExecutableNotFound if it isn't installed.
    """
    if fmt not in ("png", "svg"):
        raise ValueError(f"Unsupported format: {fmt!r}. Use 'png' or 'svg'.")
    source = graphviz.Source(dot_source)
    rendered: bytes = source.pipe(format=fmt)
    return rendered
