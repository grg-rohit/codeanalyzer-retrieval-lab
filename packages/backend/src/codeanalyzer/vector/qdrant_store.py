"""QdrantVectorStore — VectorStore backed by Qdrant.

One Qdrant collection per repository (named by repository_id).
All payload fields are stored alongside each vector so they can be
returned with search results without a round-trip to the metadata store.

Required payload keys on every point:
  entity_id, entity_type, file_path, start_line, end_line, repository_id

Security: chunk text is never stored in Qdrant payload or logs.
"""

from __future__ import annotations

from typing import Any

import structlog

from codeanalyzer.providers.vector_store import (
    SearchResult,
    VectorPoint,
    VectorStore,
)

logger = structlog.get_logger(__name__)


class QdrantVectorStore(VectorStore):
    """VectorStore backed by Qdrant v1.9.x."""

    name = "qdrant"

    def __init__(self, host: str = "", port: int = 0, api_key: str = "") -> None:
        self._host = host
        self._port = port
        self._api_key = api_key
        self._client: Any | None = None

    def _get_client(self) -> Any:
        if self._client is None:
            from qdrant_client import AsyncQdrantClient

            from codeanalyzer.config import get_settings

            s = get_settings()
            host = self._host or s.qdrant_host
            port = self._port or s.qdrant_port
            api_key = self._api_key or s.qdrant_api_key or None
            self._client = AsyncQdrantClient(host=host, port=port, api_key=api_key)
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None

    # ── Collection management ─────────────────────────────────────────────────

    async def ensure_collection(self, collection: str, dimension: int) -> None:
        from qdrant_client.models import Distance, VectorParams

        client = self._get_client()
        exists = await client.collection_exists(collection)
        if not exists:
            await client.create_collection(
                collection_name=collection,
                vectors_config=VectorParams(size=dimension, distance=Distance.COSINE),
            )
            logger.info("qdrant collection created", collection=collection, dim=dimension)

    async def delete_collection(self, collection: str) -> None:
        client = self._get_client()
        exists = await client.collection_exists(collection)
        if exists:
            await client.delete_collection(collection)
            logger.info("qdrant collection deleted", collection=collection)

    # ── Write ─────────────────────────────────────────────────────────────────

    async def upsert(self, collection: str, points: list[VectorPoint]) -> None:
        if not points:
            return
        from qdrant_client.models import PointStruct

        client = self._get_client()
        qdrant_points = [
            PointStruct(id=p.id, vector=p.vector, payload=p.payload)
            for p in points
        ]
        await client.upsert(collection_name=collection, points=qdrant_points, wait=True)

    async def delete(self, collection: str, ids: list[str]) -> None:
        if not ids:
            return
        from qdrant_client.models import PointIdsList

        client = self._get_client()
        await client.delete(
            collection_name=collection,
            points_selector=PointIdsList(points=ids),
            wait=True,
        )

    # ── Read ──────────────────────────────────────────────────────────────────

    async def search(
        self,
        collection: str,
        query_vector: list[float],
        *,
        top_k: int = 10,
        score_threshold: float = 0.0,
        filter_payload: dict[str, Any] | None = None,
    ) -> list[SearchResult]:
        from qdrant_client.models import FieldCondition, Filter, MatchValue

        client = self._get_client()

        qdrant_filter = None
        if filter_payload:
            conditions = [
                FieldCondition(key=k, match=MatchValue(value=v))
                for k, v in filter_payload.items()
            ]
            qdrant_filter = Filter(must=conditions)

        hits = await client.search(
            collection_name=collection,
            query_vector=query_vector,
            limit=top_k,
            score_threshold=score_threshold if score_threshold > 0 else None,
            query_filter=qdrant_filter,
            with_payload=True,
        )
        return [
            SearchResult(id=str(h.id), score=h.score, payload=h.payload or {})
            for h in hits
        ]

    async def count(self, collection: str) -> int:
        client = self._get_client()
        exists = await client.collection_exists(collection)
        if not exists:
            return 0
        info = await client.get_collection(collection)
        return info.points_count or 0

    # ── Health ────────────────────────────────────────────────────────────────

    async def is_available(self) -> bool:
        try:
            await self._get_client().get_collections()
            return True
        except Exception:
            return False
