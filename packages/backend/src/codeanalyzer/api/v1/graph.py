"""REST endpoints for the graph store — Phase 3.

GET  /api/v1/graph/nodes                list nodes (filter ?repo=&type=)
GET  /api/v1/graph/nodes/{id}           get one node
GET  /api/v1/graph/nodes/{id}/neighbours  get neighbour nodes
GET  /api/v1/graph/paths?from=&to=      find shortest path
POST /api/v1/graph/build                trigger scan+parse+graph build
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from codeanalyzer.auth.middleware import TenantContext, get_current_tenant

router = APIRouter(prefix="/graph", tags=["graph"])


def _get_stores() -> tuple[Any, Any]:
    """Return (meta_store, graph_store) matching the current RUNTIME_MODE."""
    from codeanalyzer.graph.factory import get_graph_store
    from codeanalyzer.metadata.factory import get_metadata_store

    return get_metadata_store(), get_graph_store()


# ── Response schemas ──────────────────────────────────────────────────────────

class NodeOut(BaseModel):
    id: str
    entity_type: str
    repository_id: str
    branch: str = "main"
    confidence: float = 1.0
    properties: dict[str, Any] = {}

    model_config = {"from_attributes": True}


class EdgeOut(BaseModel):
    source_id: str
    target_id: str
    relationship: str
    repository_id: str = ""
    confidence: float = 1.0

    model_config = {"from_attributes": True}


class PathOut(BaseModel):
    nodes: list[NodeOut]
    edges: list[EdgeOut]


class BuildRequest(BaseModel):
    path: str
    branch: str = "main"
    commit_hash: str = ""
    skip_scan: bool = False
    skip_parse: bool = False


class BuildResponse(BaseModel):
    repository_id: str
    files_scanned: int
    files_parsed: int
    nodes_upserted: int
    edges_upserted: int
    errors: int


# ── Helpers ───────────────────────────────────────────────────────────────────

def _node_out(node: Any) -> dict[str, Any]:
    return {
        "id": node.id,
        "entity_type": node.entity_type,
        "repository_id": node.repository_id,
        "branch": node.branch,
        "confidence": node.confidence,
        "properties": node.properties,
    }


def _edge_out(edge: Any) -> dict[str, Any]:
    return {
        "source_id": edge.source_id,
        "target_id": edge.target_id,
        "relationship": edge.relationship,
        "repository_id": edge.repository_id,
        "confidence": edge.confidence,
    }


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/nodes", response_model=list[NodeOut])
async def list_nodes(
    repo: str | None = Query(None, description="Filter by repository_id"),
    type: str | None = Query(None, description="Filter by entity_type"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
) -> list[dict[str, Any]]:
    """Return graph nodes with optional filters."""
    _, graph = _get_stores()
    await graph.initialize()
    nodes = await graph.list_nodes(
        repository_id=repo,
        entity_type=type,
        limit=limit,
        offset=offset,
    )
    return [_node_out(n) for n in nodes]


@router.get("/nodes/{node_id}", response_model=NodeOut)
async def get_node(node_id: str) -> dict[str, Any]:
    """Return a single graph node by ID."""
    _, graph = _get_stores()
    await graph.initialize()
    node = await graph.get_node(node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="Node not found")
    return _node_out(node)


@router.get("/nodes/{node_id}/neighbours", response_model=list[NodeOut])
async def get_neighbours(
    node_id: str,
    relationship: str | None = Query(None),
    direction: str = Query("both", pattern="^(in|out|both)$"),
    limit: int = Query(50, ge=1, le=200),
) -> list[dict[str, Any]]:
    """Return nodes connected to a given node."""
    _, graph = _get_stores()
    await graph.initialize()
    neighbours = await graph.get_neighbours(
        node_id,
        relationship=relationship,
        direction=direction,
        limit=limit,
    )
    return [_node_out(n) for n in neighbours]


@router.get("/paths", response_model=PathOut)
async def find_path(
    source: str = Query(..., description="Source node ID"),
    target: str = Query(..., description="Target node ID"),
    max_depth: int = Query(5, ge=1, le=10),
) -> dict[str, Any]:
    """Find the shortest path between two nodes."""
    _, graph = _get_stores()
    await graph.initialize()
    result = await graph.find_path(source, target, max_depth=max_depth)
    if result is None:
        raise HTTPException(status_code=404, detail="No path found between these nodes")
    return {
        "nodes": [_node_out(n) for n in result.nodes],
        "edges": [_edge_out(e) for e in result.edges],
    }


@router.post("/build", response_model=BuildResponse)
async def build_graph_endpoint(
    body: BuildRequest,
    tenant: TenantContext = Depends(get_current_tenant),
) -> dict[str, Any]:
    """Trigger a full scan + parse + graph build for a repository."""
    from codeanalyzer.graph.build_service import build_graph
    from codeanalyzer.graph.factory import get_graph_store
    from codeanalyzer.metadata.factory import get_metadata_store

    repo_path = Path(body.path)
    if not repo_path.is_dir():
        raise HTTPException(status_code=400, detail=f"Not a directory: {body.path}")

    meta_store = get_metadata_store()
    graph_store = get_graph_store()
    stats = await build_graph(
        repo_path,
        meta_store,
        graph_store,
        branch=body.branch,
        commit_hash=body.commit_hash,
        skip_scan=body.skip_scan,
        skip_parse=body.skip_parse,
        tenant_id=tenant.tenant_id,
    )
    return stats.to_dict()
