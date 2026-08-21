"""Static graph export endpoint — Phase 9.

GET /api/v1/export?repo=<id>&format=dot|mermaid|png|svg&diagram=graph|class|er
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import PlainTextResponse, Response

router = APIRouter(prefix="/export", tags=["export"])

ExportFormat = Literal["dot", "mermaid", "png", "svg"]
DiagramType = Literal["graph", "class", "er"]

_MEDIA_TYPES: dict[str, str] = {
    "dot": "text/vnd.graphviz",
    "mermaid": "text/plain",
    "png": "image/png",
    "svg": "image/svg+xml",
}


@router.get("")
async def export_graph(
    repo: str = Query(..., description="Repository ID to export"),
    format: ExportFormat = Query("dot", description="dot | mermaid | png | svg"),
    diagram: DiagramType = Query(
        "graph", description="graph | class | er (mermaid only; ignored for dot/png/svg)"
    ),
) -> Response:
    """Export a repository's graph as Graphviz DOT/PNG/SVG or Mermaid markdown."""
    from codeanalyzer.graph.factory import get_graph_store

    graph_store = get_graph_store()
    await graph_store.initialize()

    nodes = await graph_store.list_nodes(repository_id=repo, limit=10000)
    if not nodes:
        raise HTTPException(status_code=404, detail=f"No graph data found for repository {repo!r}")

    edges = await graph_store.list_edges(repository_id=repo, limit=50000)

    if format == "dot":
        from codeanalyzer.export.graphviz_exporter import build_dot_source

        dot = build_dot_source(nodes, edges, title=f"CodeAnalyzer {repo}")
        return PlainTextResponse(dot, media_type=_MEDIA_TYPES["dot"])

    if format in ("png", "svg"):
        from codeanalyzer.export.graphviz_exporter import build_dot_source, render_bytes

        dot = build_dot_source(nodes, edges, title=f"CodeAnalyzer {repo}")
        try:
            image_bytes = render_bytes(dot, fmt=format)
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail=f"Graphviz 'dot' executable unavailable for rendering: {exc}",
            ) from exc
        return Response(content=image_bytes, media_type=_MEDIA_TYPES[format])

    # mermaid
    from codeanalyzer.export.mermaid_exporter import (
        export_class_diagram,
        export_er_diagram,
        export_flowchart,
    )

    if diagram == "class":
        mermaid = export_class_diagram(nodes, edges)
    elif diagram == "er":
        mermaid = export_er_diagram(nodes, edges)
    else:
        mermaid = export_flowchart(nodes, edges)
    return PlainTextResponse(mermaid, media_type=_MEDIA_TYPES["mermaid"])
