"""Search endpoint — Phase 4.

GET /api/v1/search   semantic vector search over embedded code chunks
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

# Module-level imports so patch() can intercept them in tests
from codeanalyzer.embeddings.factory import get_embedding_provider
from codeanalyzer.vector.embed_service import _collection_name
from codeanalyzer.vector.qdrant_store import QdrantVectorStore

router = APIRouter()


@router.get("/search")
async def semantic_search(
    q: str = Query(..., min_length=1, description="Natural-language search query"),
    repo: str | None = Query(None, description="Filter by repository_id"),
    top_k: int = Query(10, ge=1, le=50),
    score_threshold: float = Query(0.0, ge=0.0, le=1.0),
) -> list[dict[str, Any]]:
    """Return the top-k most semantically similar code chunks for query *q*.

    Results include file_path, start_line, end_line, entity_type, and a
    relevance score.  Source code text is never returned.
    """
    embedder = get_embedding_provider()
    vector_store = QdrantVectorStore()

    # Embed the query
    try:
        query_vector = await embedder.embed_text(q)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Embedding unavailable: {exc}") from exc

    # Determine which collection(s) to search
    if repo:
        collections = [_collection_name(repo)]
    else:
        try:
            client = vector_store._get_client()
            all_cols = await client.get_collections()
            collections = [c.name for c in all_cols.collections if c.name.startswith("ca_")]
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"Qdrant unavailable: {exc}") from exc

    results: list[dict[str, Any]] = []
    for col in collections:
        try:
            hits = await vector_store.search(
                col,
                query_vector,
                top_k=top_k,
                score_threshold=score_threshold,
            )
            for hit in hits:
                results.append({
                    "id": hit.id,
                    "score": round(hit.score, 4),
                    **hit.payload,
                })
        except Exception:
            continue

    results.sort(key=lambda r: r.get("score", 0), reverse=True)
    return results[:top_k]
