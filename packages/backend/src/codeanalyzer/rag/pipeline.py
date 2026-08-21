"""RAG pipeline — retrieval-augmented generation for code Q&A.

Pipeline steps:
  1. Embed the user query
  2. Search Qdrant (top_k configurable)
  3. Hydrate graph context (relationships of returned entities)
  4. Assemble prompt with retrieved chunks + graph facts
  5. Send to LLMProvider
  6. Return answer with cited sources

Privacy rules:
  - Source-code text is NEVER included in prompts.
  - Only entity metadata (file_path, entity_type, name) is assembled.
  - Secret values are never transmitted.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import structlog

from codeanalyzer.providers.embedding import EmbeddingProvider
from codeanalyzer.providers.llm import LLMProvider, Message
from codeanalyzer.providers.vector_store import VectorStore

logger = structlog.get_logger(__name__)

_SYSTEM_PROMPT = """You are a helpful code intelligence assistant.
You have access to metadata about a codebase (file paths, entity names, relationships).
Answer questions about the code structure and relationships.
Do NOT invent code or pretend to have read source files.
Cite entity names and file paths when you reference them.
Be concise and precise."""


@dataclass
class Source:
    """A cited source entity returned with the answer."""

    entity_id: str
    entity_type: str
    file_path: str
    start_line: int
    end_line: int
    score: float


@dataclass
class RAGResult:
    """Result of a RAG pipeline execution."""

    answer: str
    sources: list[Source] = field(default_factory=list)
    model: str = ""
    usage: dict[str, int] = field(default_factory=dict)
    prompt_tokens_estimate: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "answer": self.answer,
            "model": self.model,
            "usage": self.usage,
            "sources": [
                {
                    "entity_id": s.entity_id,
                    "entity_type": s.entity_type,
                    "file_path": s.file_path,
                    "start_line": s.start_line,
                    "end_line": s.end_line,
                    "score": round(s.score, 4),
                }
                for s in self.sources
            ],
        }


def _redact_secrets(text: str) -> str:
    """Replace common secret patterns with redacted placeholders."""
    from codeanalyzer.scanner.secrets import _COMPILED_PATTERNS

    for name, pattern in _COMPILED_PATTERNS:
        text = pattern.sub(f"[REDACTED:{name}]", text)
    return text


def _build_context_block(
    hits: list[dict[str, Any]],
    graph_facts: list[str],
) -> str:
    """Build the retrieval context section of the prompt."""
    lines: list[str] = []

    if hits:
        lines.append("## Retrieved code entities\n")
        for i, hit in enumerate(hits, 1):
            lines.append(
                f"{i}. [{hit.get('entity_type','?')}] `{hit.get('entity_id','?')}` "
                f"in `{hit.get('file_path','?')}` "
                f"(lines {hit.get('start_line','?')}–{hit.get('end_line','?')}, "
                f"score={round(hit.get('score', 0), 3)})"
            )

    if graph_facts:
        lines.append("\n## Related graph relationships\n")
        for fact in graph_facts[:20]:  # cap to avoid token bloat
            lines.append(f"- {fact}")

    return "\n".join(lines)


async def run_rag(
    query: str,
    embedder: EmbeddingProvider,
    vector_store: VectorStore,
    llm: LLMProvider,
    *,
    repository_id: str | None = None,
    top_k: int = 8,
    graph_store: Any | None = None,
    model: str | None = None,
    max_tokens: int = 1024,
    temperature: float = 0.2,
) -> RAGResult:
    """Execute the full RAG pipeline for a user query.

    Args:
        query: The user's natural-language question.
        embedder: Embedding provider (must already be loaded).
        vector_store: Qdrant store to search.
        llm: Language model provider.
        repository_id: Scope search to one repository (optional).
        top_k: Number of vector results to retrieve.
        graph_store: GraphStore for relationship hydration (optional).
        model: Override the LLM model name.
        max_tokens: Maximum tokens in LLM response.
        temperature: Sampling temperature.
    """
    # 1. Redact query for safety (avoid leaking secrets into logs/prompts)
    safe_query = _redact_secrets(query)

    # 2. Embed query
    try:
        query_vector = await embedder.embed_text(safe_query)
    except Exception as exc:
        logger.warning("rag_embed_failed", error=str(exc))
        return RAGResult(answer="Embedding service unavailable. Please try again later.")

    # 3. Search Qdrant
    from codeanalyzer.vector.embed_service import _collection_name

    hits: list[dict[str, Any]] = []
    sources: list[Source] = []

    if repository_id:
        collections = [_collection_name(repository_id)]
    else:
        try:
            client = getattr(vector_store, "_get_client", lambda: None)()
            if client:
                all_cols = await client.get_collections()
                collections = [c.name for c in all_cols.collections if c.name.startswith("ca_")]
            else:
                collections = []
        except Exception:
            collections = []

    for col in collections:
        try:
            results = await vector_store.search(col, query_vector, top_k=top_k)
            for r in results:
                p = r.payload
                hits.append({**p, "score": r.score})
                sources.append(Source(
                    entity_id=p.get("entity_id", ""),
                    entity_type=p.get("entity_type", "unknown"),
                    file_path=p.get("file_path", ""),
                    start_line=int(p.get("start_line", 0)),
                    end_line=int(p.get("end_line", 0)),
                    score=r.score,
                ))
        except Exception:
            continue

    # Sort by score
    hits.sort(key=lambda h: h.get("score", 0), reverse=True)
    hits = hits[:top_k]
    sources.sort(key=lambda s: s.score, reverse=True)
    sources = sources[:top_k]

    # 4. Hydrate graph context
    graph_facts: list[str] = []
    if graph_store and hits:
        entity_ids = [h.get("entity_id", "") for h in hits if h.get("entity_id")]
        for eid in entity_ids[:5]:
            try:
                neighbours = await graph_store.get_neighbours(eid, limit=10)
                for n in neighbours:
                    graph_facts.append(
                        f"`{eid}` → `{n.id}` ({n.entity_type})"
                    )
            except Exception:
                continue

    # 5. Assemble prompt
    context_block = _build_context_block(hits, graph_facts)
    user_content = f"{context_block}\n\n---\n\n## Question\n{safe_query}"

    messages = [
        Message(role="system", content=_SYSTEM_PROMPT),
        Message(role="user", content=user_content),
    ]

    # 6. Call LLM
    try:
        response = await llm.chat(
            messages, model=model, max_tokens=max_tokens, temperature=temperature
        )
        return RAGResult(
            answer=response.content,
            sources=sources,
            model=response.model,
            usage=response.usage,
        )
    except Exception as exc:
        logger.error("rag_llm_failed", error=str(exc))
        return RAGResult(
            answer="LLM service unavailable. Please check that Ollama is running.",
            sources=sources,
        )


async def stream_rag(
    query: str,
    embedder: EmbeddingProvider,
    vector_store: VectorStore,
    llm: LLMProvider,
    *,
    repository_id: str | None = None,
    top_k: int = 8,
    graph_store: Any | None = None,
    model: str | None = None,
    max_tokens: int = 1024,
    temperature: float = 0.2,
) -> AsyncIterator[tuple[str, list[Source] | None]]:
    """Streaming variant — yields (chunk_text, sources | None) tuples.

    sources is only non-None on the final sentinel yield ("", sources).
    """
    safe_query = _redact_secrets(query)

    try:
        query_vector = await embedder.embed_text(safe_query)
    except Exception:
        yield ("Embedding service unavailable.", None)
        return

    from codeanalyzer.vector.embed_service import _collection_name

    hits: list[dict[str, Any]] = []
    sources: list[Source] = []

    if repository_id:
        collections = [_collection_name(repository_id)]
    else:
        try:
            client = getattr(vector_store, "_get_client", lambda: None)()
            if client:
                all_cols = await client.get_collections()
                collections = [c.name for c in all_cols.collections if c.name.startswith("ca_")]
            else:
                collections = []
        except Exception:
            collections = []

    for col in collections:
        try:
            results = await vector_store.search(col, query_vector, top_k=top_k)
            for r in results:
                p = r.payload
                hits.append({**p, "score": r.score})
                sources.append(Source(
                    entity_id=p.get("entity_id", ""),
                    entity_type=p.get("entity_type", "unknown"),
                    file_path=p.get("file_path", ""),
                    start_line=int(p.get("start_line", 0)),
                    end_line=int(p.get("end_line", 0)),
                    score=r.score,
                ))
        except Exception:
            continue

    hits.sort(key=lambda h: h.get("score", 0), reverse=True)
    hits = hits[:top_k]
    sources.sort(key=lambda s: s.score, reverse=True)
    sources = sources[:top_k]

    graph_facts: list[str] = []
    if graph_store and hits:
        for eid in [h.get("entity_id", "") for h in hits[:5] if h.get("entity_id")]:
            try:
                for n in await graph_store.get_neighbours(eid, limit=8):
                    graph_facts.append(f"`{eid}` → `{n.id}` ({n.entity_type})")
            except Exception:
                continue

    context_block = _build_context_block(hits, graph_facts)
    user_content = f"{context_block}\n\n---\n\n## Question\n{safe_query}"
    messages = [
        Message(role="system", content=_SYSTEM_PROMPT),
        Message(role="user", content=user_content),
    ]

    try:
        async for chunk in llm.stream(messages, model=model, max_tokens=max_tokens,
                                      temperature=temperature):
            yield (chunk, None)
    except Exception as exc:
        yield (f"LLM error: {type(exc).__name__}", None)

    # Final sentinel with sources
    yield ("", sources)
