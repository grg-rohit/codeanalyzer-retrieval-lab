"""REST endpoints for parsed entities and relationships — Phase 2.

GET /api/v1/entities              list entities (filter ?repo=&type=&file=)
GET /api/v1/entities/{id}         get one entity
POST /api/v1/repositories/parse   trigger a parse run (returns stats)
GET /api/v1/relationships         list relationships (filter ?repo=&type=&source=)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from codeanalyzer.auth.middleware import TenantContext, get_current_tenant
from codeanalyzer.metadata.sqlite_store import SQLiteMetadataStore
from codeanalyzer.providers.metadata_store import MetadataStore

router = APIRouter()
_store = SQLiteMetadataStore()


def _get_store() -> MetadataStore:
    """See repositories._get_store — same RUNTIME_MODE routing / test-patch hook."""
    from codeanalyzer.config import RuntimeMode, get_settings

    settings = get_settings()
    if settings.runtime_mode in (RuntimeMode.CLOUD, RuntimeMode.HYBRID):
        from codeanalyzer.metadata.postgres_store import PostgresMetadataStore

        return PostgresMetadataStore()
    return _store

# ── Response schemas ──────────────────────────────────────────────────────────

VALID_ENTITY_TYPES = {
    "repository", "branch", "commit", "pull_request", "directory", "file",
    "module", "package", "external_package", "class", "interface", "function",
    "method", "variable", "component", "hook", "endpoint", "controller",
    "service", "event", "queue", "model", "table", "column", "migration",
    "serializer", "schema", "configuration", "environment_variable", "test",
}


class EntityOut(BaseModel):
    id: str
    entity_type: str = ""
    repository_id: str
    name: str = ""
    source_file: str | None = None
    start_line: int | None = None
    end_line: int | None = None
    confidence: float = 1.0

    model_config = {"from_attributes": True}


class RelationshipOut(BaseModel):
    id: str
    repository_id: str
    source_entity: str
    target_entity: str
    relationship_type: str
    source_file: str | None = None
    confidence: float = 1.0

    model_config = {"from_attributes": True}


class ParseRequest(BaseModel):
    path: str
    branch: str = "main"
    commit_hash: str = ""


class ParseResponse(BaseModel):
    repository_id: str
    files_parsed: int
    files_skipped_unchanged: int
    files_skipped_secret: int
    files_skipped_unsupported: int
    entities_upserted: int
    relationships_upserted: int
    errors: int


# ── Entities ──────────────────────────────────────────────────────────────────

@router.get("/entities", response_model=list[dict[str, Any]])
async def list_entities(
    repo: str | None = Query(None, description="Filter by repository_id"),
    type: str | None = Query(None, description="Entity type (class, function, …)"),
    file: str | None = Query(None, description="Filter by source_file path"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    tenant: TenantContext = Depends(get_current_tenant),
) -> list[dict[str, Any]]:
    """Return parsed code entities with optional filters."""
    store = _get_store()
    await store.initialize()
    if type and type not in VALID_ENTITY_TYPES:
        raise HTTPException(status_code=400, detail=f"Unknown entity type: {type!r}")
    entity_type = type or "function"
    filters: dict[str, Any] = {}
    if repo:
        filters["repository_id"] = repo
    if file:
        filters["source_file"] = file
    rows = await store.list_entities(
        entity_type, filters=filters, limit=limit, offset=offset, tenant_id=tenant.tenant_id
    )
    # Stamp entity_type onto each row since the table doesn't store it
    for row in rows:
        row.setdefault("entity_type", entity_type)
    return rows


@router.get("/entities/{entity_type}/{entity_id}", response_model=dict[str, Any])
async def get_entity(
    entity_type: str,
    entity_id: str,
    tenant: TenantContext = Depends(get_current_tenant),
) -> dict[str, Any]:
    """Return a single entity by type + ID."""
    store = _get_store()
    await store.initialize()
    if entity_type not in VALID_ENTITY_TYPES:
        raise HTTPException(status_code=400, detail=f"Unknown entity type: {entity_type!r}")
    entity = await store.get_entity(entity_type, entity_id, tenant_id=tenant.tenant_id)
    if entity is None:
        raise HTTPException(status_code=404, detail="Entity not found")
    entity.setdefault("entity_type", entity_type)
    return entity


# ── Parse trigger ─────────────────────────────────────────────────────────────

@router.post("/repositories/parse", response_model=ParseResponse)
async def parse_repository_endpoint(
    body: ParseRequest,
    tenant: TenantContext = Depends(get_current_tenant),
) -> dict[str, Any]:
    """Trigger a parse run on a repository path."""
    from codeanalyzer.parsers.parse_service import parse_repository

    repo_path = Path(body.path)
    if not repo_path.is_dir():
        raise HTTPException(status_code=400, detail=f"Not a directory: {body.path}")
    store = _get_store()
    await store.initialize()
    stats = await parse_repository(
        repo_path,
        store,
        branch=body.branch,
        commit_hash=body.commit_hash,
        tenant_id=tenant.tenant_id,
    )
    return stats.to_dict()


# ── Relationships ─────────────────────────────────────────────────────────────

@router.get("/relationships", response_model=list[dict[str, Any]])
async def list_relationships(
    repo: str | None = Query(None),
    type: str | None = Query(None, description="Relationship type (CALLS, IMPORTS, …)"),
    source: str | None = Query(None, description="Filter by source entity name"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    tenant: TenantContext = Depends(get_current_tenant),
) -> list[dict[str, Any]]:
    """Return structural relationships with optional filters."""
    store = _get_store()
    await store.initialize()
    return await store.list_relationships(
        repository_id=repo,
        relationship_type=type,
        source_entity=source,
        limit=limit,
        offset=offset,
        tenant_id=tenant.tenant_id,
    )
