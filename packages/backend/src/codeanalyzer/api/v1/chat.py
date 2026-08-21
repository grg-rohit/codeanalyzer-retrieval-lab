"""Chat and PR review endpoints — Phase 5.

POST /api/v1/chat           streaming SSE chat with RAG context
POST /api/v1/review/diff    structured PR diff review
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from codeanalyzer.embeddings.factory import get_embedding_provider
from codeanalyzer.llm.factory import get_llm_provider
from codeanalyzer.vector.qdrant_store import QdrantVectorStore

router = APIRouter()


# ── Request / response schemas ────────────────────────────────────────────────

class ChatRequest(BaseModel):
    message: str
    repository_id: str | None = None
    top_k: int = 8
    model: str | None = None
    max_tokens: int = 1024
    temperature: float = 0.2


class DiffReviewRequest(BaseModel):
    diff: str
    repository_id: str | None = None
    model: str | None = None
    max_tokens: int = 1024


class DiffReviewResponse(BaseModel):
    summary: str
    risk_areas: list[str]
    suggestions: list[str]
    changed_entities: list[str]
    model: str
    usage: dict[str, int]


# ── Chat (SSE streaming) ──────────────────────────────────────────────────────

@router.post("/chat")
async def chat_endpoint(body: ChatRequest) -> StreamingResponse:
    """Stream a RAG-augmented chat response as Server-Sent Events.

    Each SSE event is either:
      data: {"type":"chunk","text":"..."}
    or the final event:
      data: {"type":"done","sources":[...]}
    """
    from codeanalyzer.rag.pipeline import stream_rag

    embedder = get_embedding_provider()
    vector_store = QdrantVectorStore()
    llm = get_llm_provider()

    async def _generate() -> AsyncIterator[str]:
        async for chunk, sources in stream_rag(
            body.message,
            embedder,
            vector_store,
            llm,
            repository_id=body.repository_id,
            top_k=body.top_k,
            model=body.model,
            max_tokens=body.max_tokens,
            temperature=body.temperature,
        ):
            if sources is not None:
                # Final sentinel
                payload = json.dumps({
                    "type": "done",
                    "sources": [
                        {
                            "entity_id": s.entity_id,
                            "entity_type": s.entity_type,
                            "file_path": s.file_path,
                            "start_line": s.start_line,
                            "end_line": s.end_line,
                            "score": round(s.score, 4),
                        }
                        for s in sources
                    ],
                })
            else:
                payload = json.dumps({"type": "chunk", "text": chunk})
            yield f"data: {payload}\n\n"

    return StreamingResponse(
        _generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# ── PR diff review ────────────────────────────────────────────────────────────

@router.post("/review/diff", response_model=DiffReviewResponse)
async def review_diff_endpoint(body: DiffReviewRequest) -> dict[str, Any]:
    """Review a unified diff and return a structured analysis."""
    from codeanalyzer.rag.pr_review import review_diff

    if not body.diff.strip():
        raise HTTPException(status_code=400, detail="diff must not be empty")

    llm = get_llm_provider()
    result = await review_diff(
        body.diff,
        llm,
        repository_id=body.repository_id,
        model=body.model,
        max_tokens=body.max_tokens,
    )
    return result.to_dict()
