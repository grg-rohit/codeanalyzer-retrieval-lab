"""Mermaid markdown export — flowchart, class diagram, and ER diagram.

Pure string construction; Mermaid diagrams render client-side (GitHub,
most IDEs, the frontend's own markdown viewer), so there is nothing to
shell out to here — unlike graphviz_exporter.py, which needs the system
`dot` binary to rasterize.
"""

from __future__ import annotations

import re

from codeanalyzer.providers.graph_store import GraphEdge, GraphNode

_SAFE_ID = re.compile(r"[^A-Za-z0-9_]")


def _mermaid_id(node_id: str) -> str:
    """Mermaid node/class IDs must be alnum/underscore; sanitize ours."""
    safe = _SAFE_ID.sub("_", node_id)
    return f"n_{safe}" if safe and safe[0].isdigit() else safe or "n"


def _label(node: GraphNode) -> str:
    name = node.properties.get("name") or node.properties.get("qualified_name") or node.id
    return str(name).replace('"', "'")


def export_flowchart(nodes: list[GraphNode], edges: list[GraphEdge]) -> str:
    """General-purpose flowchart of every node/edge in the graph."""
    lines = ["flowchart LR"]
    id_map = {n.id: _mermaid_id(n.id) for n in nodes}

    for node in nodes:
        lines.append(f'    {id_map[node.id]}["{_label(node)}\\n({node.entity_type})"]')

    for edge in edges:
        if edge.source_id not in id_map or edge.target_id not in id_map:
            continue
        lines.append(
            f"    {id_map[edge.source_id]} -->|{edge.relationship}| {id_map[edge.target_id]}"
        )

    return "\n".join(lines)


def export_class_diagram(nodes: list[GraphNode], edges: list[GraphEdge]) -> str:
    """Mermaid classDiagram for class/interface entities and their
    EXTENDS/IMPLEMENTS/DEFINES relationships.
    """
    class_nodes = [n for n in nodes if n.entity_type in ("class", "interface")]
    class_ids = {n.id for n in class_nodes}
    method_nodes = [n for n in nodes if n.entity_type == "method"]

    lines = ["classDiagram"]
    for node in class_nodes:
        name = _label(node).replace(" ", "_")
        lines.append(f"    class {name} {{")
        if node.entity_type == "interface":
            lines.append("        <<interface>>")
        lines.append("    }")

    # Attach methods to their owning class via DEFINES edges
    method_by_id = {n.id: n for n in method_nodes}
    for edge in edges:
        if edge.relationship != "DEFINES":
            continue
        if edge.source_id not in class_ids or edge.target_id not in method_by_id:
            continue
        owner = next(n for n in class_nodes if n.id == edge.source_id)
        method = method_by_id[edge.target_id]
        lines.append(f"    {_label(owner).replace(' ', '_')} : +{_label(method)}()")

    for edge in edges:
        if edge.source_id not in class_ids:
            continue
        source = next(n for n in class_nodes if n.id == edge.source_id)
        if edge.relationship == "EXTENDS":
            lines.append(f"    <<target:{edge.target_id}>> <|-- {_label(source).replace(' ', '_')}")
        elif edge.relationship == "IMPLEMENTS":
            lines.append(f"    <<target:{edge.target_id}>> <|.. {_label(source).replace(' ', '_')}")

    # Resolve the placeholder target labels (base class/interface may not be
    # in this repository's node set, e.g. a stdlib base class) to their
    # display name, or leave the raw identifier if we don't have a node for it.
    target_label_by_id = {n.id: _label(n).replace(" ", "_") for n in nodes}
    resolved: list[str] = []
    for line in lines:
        if line.strip().startswith("<<target:"):
            target_id = line.split("<<target:", 1)[1].split(">>", 1)[0]
            label = target_label_by_id.get(target_id, target_id)
            resolved.append(line.replace(f"<<target:{target_id}>>", label))
        else:
            resolved.append(line)

    return "\n".join(resolved)


def export_er_diagram(nodes: list[GraphNode], edges: list[GraphEdge]) -> str:
    """Mermaid erDiagram for `table` entities, showing `column` children and
    any relationship between two tables as a generic one-to-many edge.
    """
    tables = [n for n in nodes if n.entity_type == "table"]
    columns = {n.id: n for n in nodes if n.entity_type == "column"}

    if not tables:
        return "erDiagram\n    %% No table entities found in this repository's graph"

    lines = ["erDiagram"]
    table_ids = {n.id for n in tables}

    for table in tables:
        table_name = _label(table).replace(" ", "_").upper()
        lines.append(f"    {table_name} {{")
        for edge in edges:
            if edge.source_id == table.id and edge.target_id in columns:
                col = columns[edge.target_id]
                data_type = col.properties.get("data_type") or "string"
                lines.append(f"        {data_type} {_label(col)}")
        lines.append("    }")

    seen_pairs: set[tuple[str, str]] = set()
    for edge in edges:
        if edge.source_id in table_ids and edge.target_id in table_ids:
            pair = (edge.source_id, edge.target_id)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            source_name = _label(next(t for t in tables if t.id == edge.source_id)).replace(" ", "_").upper()
            target_name = _label(next(t for t in tables if t.id == edge.target_id)).replace(" ", "_").upper()
            lines.append(f'    {source_name} ||--o{{ {target_name} : "{edge.relationship.lower()}"')

    return "\n".join(lines)
