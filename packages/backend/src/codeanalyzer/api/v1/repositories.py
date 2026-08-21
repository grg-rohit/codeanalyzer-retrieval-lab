"""REST endpoints for repositories and files — Phase 1.

GET /api/v1/repositories          list all repositories
GET /api/v1/repositories/{id}     get one repository
GET /api/v1/files                 list files (filter by ?repo=<id>)
GET /api/v1/files/{id}            get one file
POST /api/v1/repositories/scan    trigger a scan (returns stats)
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
    """Return the metadata store for the current RUNTIME_MODE.

    Kept as a module-level ``_store`` singleton for local/auto mode so
    existing tests can patch ``codeanalyzer.api.v1.repositories._store``
    directly; cloud/hybrid mode routes to PostgresMetadataStore instead.
    """
    from codeanalyzer.config import RuntimeMode, get_settings

    settings = get_settings()
    if settings.runtime_mode in (RuntimeMode.CLOUD, RuntimeMode.HYBRID):
        from codeanalyzer.metadata.postgres_store import PostgresMetadataStore

        return PostgresMetadataStore()
    return _store


# ── Response schemas ──────────────────────────────────────────────────────────


class RepositoryOut(BaseModel):
    id: str
    name: str
    path: str
    branch: str
    commit_hash: str
    scanned_at: str | None = None

    model_config = {"from_attributes": True}


class FileOut(BaseModel):
    id: str
    repository_id: str
    path: str
    language: str | None = None
    size_bytes: int
    is_binary: int
    is_secret: int
    content_hash: str

    model_config = {"from_attributes": True}


class ScanRequest(BaseModel):
    path: str
    branch: str = "main"
    commit_hash: str = ""


class ScanResponse(BaseModel):
    repository_id: str
    total_files: int
    new_files: int
    updated_files: int
    skipped_unchanged: int
    skipped_secret: int
    skipped_binary: int
    errors: int


# ── Repositories ──────────────────────────────────────────────────────────────


@router.get("/repositories", response_model=list[RepositoryOut])
async def list_repositories(
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    tenant: TenantContext = Depends(get_current_tenant),
) -> list[dict[str, Any]]:
    """Return all scanned repositories belonging to the current tenant."""
    store = _get_store()
    await store.initialize()
    return await store.list_entities(
        "repository", limit=limit, offset=offset, tenant_id=tenant.tenant_id
    )


@router.get("/repositories/{repository_id}", response_model=RepositoryOut)
async def get_repository(
    repository_id: str,
    tenant: TenantContext = Depends(get_current_tenant),
) -> dict[str, Any]:
    """Return a single repository by ID."""
    store = _get_store()
    await store.initialize()
    entity = await store.get_entity("repository", repository_id, tenant_id=tenant.tenant_id)
    if entity is None:
        raise HTTPException(status_code=404, detail="Repository not found")
    return entity


@router.post("/repositories/scan", response_model=ScanResponse)
async def scan_repository_endpoint(
    body: ScanRequest,
    tenant: TenantContext = Depends(get_current_tenant),
) -> dict[str, Any]:
    """Trigger a repository scan and return the resulting stats."""
    from codeanalyzer.scanner.file_scanner import scan_repository

    repo_path = Path(body.path)
    if not repo_path.is_dir():
        raise HTTPException(
            status_code=400, detail=f"Path does not exist or is not a directory: {body.path}"
        )

    store = _get_store()
    await store.initialize()
    stats = await scan_repository(
        repo_path,
        store,
        branch=body.branch,
        commit_hash=body.commit_hash,
        tenant_id=tenant.tenant_id,
    )
    return stats.to_dict()


# ── Files ─────────────────────────────────────────────────────────────────────


@router.get("/files", response_model=list[FileOut])
async def list_files(
    repo: str | None = Query(None, description="Filter by repository_id"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    tenant: TenantContext = Depends(get_current_tenant),
) -> list[dict[str, Any]]:
    """Return files, optionally filtered by repository."""
    store = _get_store()
    await store.initialize()
    filters: dict[str, Any] = {}
    if repo:
        filters["repository_id"] = repo
    return await store.list_entities(
        "file", filters=filters, limit=limit, offset=offset, tenant_id=tenant.tenant_id
    )


@router.get("/files/{file_id}", response_model=FileOut)
async def get_file(
    file_id: str,
    tenant: TenantContext = Depends(get_current_tenant),
) -> dict[str, Any]:
    """Return a single file entity by ID."""
    store = _get_store()
    await store.initialize()
    entity = await store.get_entity("file", file_id, tenant_id=tenant.tenant_id)
    if entity is None:
        raise HTTPException(status_code=404, detail="File not found")
    return entity
