"""Top-level /api/v1 router.

Individual feature routers are registered here as they are implemented in
later phases.  Phase 0 registers only a stub so the router mounts cleanly.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from codeanalyzer.api.v1.chat import router as chat_router
from codeanalyzer.api.v1.entities import router as entities_router
from codeanalyzer.api.v1.export import router as export_router
from codeanalyzer.api.v1.graph import router as graph_router
from codeanalyzer.api.v1.jobs import router as jobs_router
from codeanalyzer.api.v1.repositories import router as repo_router
from codeanalyzer.api.v1.search import router as search_router
from codeanalyzer.auth.middleware import get_current_tenant

# Every route under /api/v1 requires a resolved tenant (Phase 7). In
# local/auto RUNTIME_MODE this is a no-op (implicit "local" tenant, no
# token needed); in cloud/hybrid mode it enforces a valid Bearer token.
router = APIRouter(dependencies=[Depends(get_current_tenant)])


@router.get("/status", tags=["meta"])
async def api_status() -> dict[str, str]:
    """Confirm the API v1 prefix is reachable."""
    return {"status": "ok", "version": "v1"}


# Phase 1 — repositories + files
router.include_router(repo_router, tags=["repositories"])

# Phase 2 — entities + relationships + parse trigger
router.include_router(entities_router, tags=["entities"])

# Phase 3 — graph nodes, paths, and build trigger
router.include_router(graph_router)

# Phase 4 — semantic search
router.include_router(search_router, tags=["search"])

# Phase 5 — chat (SSE) and PR diff review
router.include_router(chat_router, tags=["chat"])

# Phase 8 — background jobs (queue + SSE progress)
router.include_router(jobs_router)

# Phase 9 — static graph export (DOT/PNG/SVG/Mermaid)
router.include_router(export_router)
