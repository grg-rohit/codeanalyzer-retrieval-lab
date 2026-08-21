"""Phase 4 tests — embeddings, chunker, embed service, search endpoint.

All tests are unit tests: Qdrant and sentence-transformers are mocked so
no Docker stack is required.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

PY_FIXTURE = Path(__file__).parent / "fixtures" / "py_repo"
TS_FIXTURE = Path(__file__).parent / "fixtures" / "ts_repo"

# ── Shared helpers ─────────────────────────────────────────────────────────────

def _make_meta_store(tmp_db: str = "") -> Any:
    from codeanalyzer.db.session import reset_engine
    from codeanalyzer.metadata.sqlite_store import SQLiteMetadataStore

    if not tmp_db:
        tmp_db = tempfile.mktemp(suffix=".db")
    reset_engine(tmp_db)
    return SQLiteMetadataStore()


def _fake_embedder(dim: int = 8) -> Any:
    """Return a mock EmbeddingProvider that returns zero vectors."""
    from codeanalyzer.providers.embedding import EmbeddingProvider

    class FakeEmbedder(EmbeddingProvider):
        name = "fake"

        @property
        def dimension(self) -> int:
            return dim

        async def embed_text(self, text: str) -> list[float]:
            return [0.0] * dim

        async def embed_batch(self, texts: list[str]) -> list[list[float]]:
            return [[0.0] * dim for _ in texts]

        async def is_available(self) -> bool:
            return True

    return FakeEmbedder()


def _fake_vector_store() -> Any:
    """Return a mock VectorStore that records upserted points in memory."""
    from codeanalyzer.providers.vector_store import SearchResult, VectorStore

    class InMemoryVectorStore(VectorStore):
        name = "inmemory"

        def __init__(self) -> None:
            self._collections: dict[str, list[Any]] = {}

        async def ensure_collection(self, collection: str, dimension: int) -> None:
            self._collections.setdefault(collection, [])

        async def delete_collection(self, collection: str) -> None:
            self._collections.pop(collection, None)

        async def upsert(self, collection: str, points: list[Any]) -> None:
            col = self._collections.setdefault(collection, [])
            existing_ids = {p.id for p in col}
            for p in points:
                if p.id in existing_ids:
                    col[:] = [x for x in col if x.id != p.id]
                col.append(p)

        async def delete(self, collection: str, ids: list[str]) -> None:
            if collection in self._collections:
                self._collections[collection] = [
                    p for p in self._collections[collection] if p.id not in ids
                ]

        async def search(
            self, collection: str, query_vector: list[float], *,
            top_k: int = 10, score_threshold: float = 0.0,
            filter_payload: dict[str, Any] | None = None,
        ) -> list[SearchResult]:
            points = self._collections.get(collection, [])
            # Return first top_k with score 1.0 (fake cosine similarity)
            results = []
            for p in points[:top_k]:
                if filter_payload and not all(
                    p.payload.get(k) == v for k, v in filter_payload.items()
                ):
                    continue
                results.append(SearchResult(id=p.id, score=1.0, payload=p.payload))
            return results

        async def count(self, collection: str) -> int:
            return len(self._collections.get(collection, []))

        async def is_available(self) -> bool:
            return True

    return InMemoryVectorStore()


# ── Chunker tests ──────────────────────────────────────────────────────────────

class TestChunkText:
    def test_short_text_returns_one_chunk(self):
        from codeanalyzer.vector.chunker import chunk_text

        chunks = chunk_text("def foo():\n    return 1\n", "src/foo.py", "repo-x")
        assert len(chunks) == 1
        assert chunks[0].file_path == "src/foo.py"
        assert chunks[0].start_line == 1

    def test_empty_text_returns_no_chunks(self):
        from codeanalyzer.vector.chunker import chunk_text

        assert chunk_text("", "f.py", "r") == []
        assert chunk_text("   \n\n  ", "f.py", "r") == []

    def test_long_text_splits_into_multiple_chunks(self):
        from codeanalyzer.vector.chunker import MAX_CHARS, chunk_text

        # Build a text just over 3× MAX_CHARS
        line = "x = 1  # padding\n"
        long_text = line * (MAX_CHARS * 3 // len(line) + 1)
        chunks = chunk_text(long_text, "big.py", "repo-x")
        assert len(chunks) >= 2

    def test_chunk_ids_are_deterministic(self):
        from codeanalyzer.vector.chunker import chunk_text

        c1 = chunk_text("hello world\n", "f.py", "r")
        c2 = chunk_text("hello world\n", "f.py", "r")
        assert c1[0].chunk_id == c2[0].chunk_id

    def test_chunk_ids_differ_by_file(self):
        from codeanalyzer.vector.chunker import chunk_text

        c1 = chunk_text("hello\n", "a.py", "r")
        c2 = chunk_text("hello\n", "b.py", "r")
        assert c1[0].chunk_id != c2[0].chunk_id

    def test_chunk_ids_differ_by_repo(self):
        from codeanalyzer.vector.chunker import chunk_text

        c1 = chunk_text("hello\n", "f.py", "repo-a")
        c2 = chunk_text("hello\n", "f.py", "repo-b")
        assert c1[0].chunk_id != c2[0].chunk_id

    def test_token_estimate_positive(self):
        from codeanalyzer.vector.chunker import chunk_text

        chunks = chunk_text("def add(a, b):\n    return a + b\n", "f.py", "r")
        assert chunks[0].token_estimate() >= 1

    def test_token_estimate_under_limit(self):
        from codeanalyzer.vector.chunker import MAX_TOKENS, chunk_text

        short = "x = 1\n"
        chunks = chunk_text(short, "f.py", "r")
        assert all(c.token_estimate() <= MAX_TOKENS for c in chunks)


class TestChunkEntities:
    def test_with_located_entities_produces_entity_chunks(self):
        from codeanalyzer.vector.chunker import chunk_entities

        content = "class Foo:\n    def bar(self):\n        pass\n\ndef baz():\n    return 1\n"
        entities = [
            {"id": "e1", "entity_type": "class",    "start_line": 1, "end_line": 3},
            {"id": "e2", "entity_type": "function",  "start_line": 5, "end_line": 6},
        ]
        chunks = chunk_entities("f.py", content, entities, "repo-x")
        assert len(chunks) >= 2
        entity_ids = {c.entity_id for c in chunks}
        assert "e1" in entity_ids or "e2" in entity_ids

    def test_no_entities_falls_back_to_plain_chunks(self):
        from codeanalyzer.vector.chunker import chunk_entities

        content = "x = 1\ny = 2\n"
        chunks = chunk_entities("f.py", content, [], "repo-x")
        assert len(chunks) >= 1
        assert all(c.entity_type == "file" for c in chunks)

    def test_entities_without_line_numbers_fall_back(self):
        from codeanalyzer.vector.chunker import chunk_entities

        entities = [{"id": "e1", "entity_type": "function"}]  # no start_line
        chunks = chunk_entities("f.py", "def foo(): pass\n", entities, "repo-x")
        assert len(chunks) >= 1

    def test_chunk_payload_has_metadata(self):
        from codeanalyzer.vector.chunker import chunk_entities

        content = "def foo():\n    return 1\n"
        entities = [{"id": "e1", "entity_type": "function", "start_line": 1, "end_line": 2}]
        chunks = chunk_entities("src/mod.py", content, entities, "repo-x")
        assert all(c.file_path == "src/mod.py" for c in chunks)
        assert all(c.repository_id == "repo-x" for c in chunks)
        assert all(c.start_line >= 1 for c in chunks)


# ── Embedding provider tests ───────────────────────────────────────────────────

class TestFakeEmbedder:
    @pytest.mark.asyncio
    async def test_embed_text_returns_vector(self):
        emb = _fake_embedder(dim=8)
        v = await emb.embed_text("hello world")
        assert len(v) == 8
        assert all(isinstance(x, float) for x in v)

    @pytest.mark.asyncio
    async def test_embed_batch_returns_one_per_input(self):
        emb = _fake_embedder(dim=8)
        vecs = await emb.embed_batch(["a", "b", "c"])
        assert len(vecs) == 3
        assert all(len(v) == 8 for v in vecs)

    @pytest.mark.asyncio
    async def test_embed_batch_empty_returns_empty(self):
        emb = _fake_embedder()
        assert await emb.embed_batch([]) == []


class TestLocalEmbedderFactory:
    def test_force_local_returns_local_embedder(self):
        from codeanalyzer.embeddings.factory import get_embedding_provider
        from codeanalyzer.embeddings.local_embedder import LocalEmbedder

        prov = get_embedding_provider(force_local=True)
        assert isinstance(prov, LocalEmbedder)

    def test_local_mode_returns_local_embedder(self):
        os.environ["RUNTIME_MODE"] = "local"
        from codeanalyzer.config import get_settings
        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.embeddings.factory import get_embedding_provider
        from codeanalyzer.embeddings.local_embedder import LocalEmbedder

        prov = get_embedding_provider()
        assert isinstance(prov, LocalEmbedder)
        os.environ["RUNTIME_MODE"] = "local"
        get_settings.cache_clear()  # type: ignore[attr-defined]

    def test_cloud_mode_no_key_falls_back_to_local(self):
        os.environ["RUNTIME_MODE"] = "cloud"
        os.environ["OPENROUTER_API_KEY"] = ""
        from codeanalyzer.config import get_settings
        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.embeddings.factory import get_embedding_provider
        from codeanalyzer.embeddings.local_embedder import LocalEmbedder

        prov = get_embedding_provider()
        assert isinstance(prov, LocalEmbedder)
        os.environ["RUNTIME_MODE"] = "local"
        get_settings.cache_clear()  # type: ignore[attr-defined]


class TestOpenRouterEmbedder:
    @pytest.mark.asyncio
    async def test_no_key_with_fallback_uses_fallback(self):
        from codeanalyzer.embeddings.openrouter_embedder import OpenRouterEmbedder

        fallback = _fake_embedder(dim=4)
        emb = OpenRouterEmbedder(api_key="", fallback=fallback)
        result = await emb.embed_batch(["hello"])
        assert result == [[0.0, 0.0, 0.0, 0.0]]

    @pytest.mark.asyncio
    async def test_no_key_no_fallback_raises(self):
        from codeanalyzer.embeddings.openrouter_embedder import OpenRouterEmbedder

        emb = OpenRouterEmbedder(api_key="", fallback=None)
        with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
            await emb.embed_batch(["hello"])

    @pytest.mark.asyncio
    async def test_http_error_falls_back(self):
        import httpx

        from codeanalyzer.embeddings.openrouter_embedder import OpenRouterEmbedder

        fallback = _fake_embedder(dim=4)
        emb = OpenRouterEmbedder(api_key="fake-key", fallback=fallback)
        with patch("httpx.AsyncClient.post", side_effect=httpx.ConnectError("refused")):
            result = await emb.embed_batch(["hello"])
        assert result == [[0.0, 0.0, 0.0, 0.0]]

    @pytest.mark.asyncio
    async def test_is_available_with_key(self):
        from codeanalyzer.embeddings.openrouter_embedder import OpenRouterEmbedder

        emb = OpenRouterEmbedder(api_key="sk-test")
        assert await emb.is_available() is True

    @pytest.mark.asyncio
    async def test_is_available_without_key(self):
        from codeanalyzer.embeddings.openrouter_embedder import OpenRouterEmbedder

        emb = OpenRouterEmbedder(api_key="")
        assert await emb.is_available() is False


# ── In-memory vector store tests ───────────────────────────────────────────────

class TestInMemoryVectorStore:
    @pytest.mark.asyncio
    async def test_upsert_and_count(self):
        from codeanalyzer.providers.vector_store import VectorPoint

        store = _fake_vector_store()
        await store.ensure_collection("col1", 4)
        pts = [VectorPoint(id=f"p{i}", vector=[0.0]*4, payload={"f": i}) for i in range(5)]
        await store.upsert("col1", pts)
        assert await store.count("col1") == 5

    @pytest.mark.asyncio
    async def test_upsert_is_idempotent(self):
        from codeanalyzer.providers.vector_store import VectorPoint

        store = _fake_vector_store()
        await store.ensure_collection("col1", 4)
        pt = VectorPoint(id="p1", vector=[0.0]*4, payload={})
        await store.upsert("col1", [pt])
        await store.upsert("col1", [pt])
        assert await store.count("col1") == 1

    @pytest.mark.asyncio
    async def test_delete_removes_points(self):
        from codeanalyzer.providers.vector_store import VectorPoint

        store = _fake_vector_store()
        await store.ensure_collection("col1", 4)
        pts = [VectorPoint(id=f"p{i}", vector=[0.0]*4, payload={}) for i in range(3)]
        await store.upsert("col1", pts)
        await store.delete("col1", ["p0", "p1"])
        assert await store.count("col1") == 1

    @pytest.mark.asyncio
    async def test_search_returns_results(self):
        from codeanalyzer.providers.vector_store import VectorPoint

        store = _fake_vector_store()
        await store.ensure_collection("col1", 4)
        pts = [VectorPoint(id=f"p{i}", vector=[float(i)]*4,
                           payload={"file_path": f"f{i}.py"}) for i in range(5)]
        await store.upsert("col1", pts)
        results = await store.search("col1", [0.0]*4, top_k=3)
        assert len(results) == 3
        assert all(r.score == 1.0 for r in results)

    @pytest.mark.asyncio
    async def test_search_with_payload_filter(self):
        from codeanalyzer.providers.vector_store import VectorPoint

        store = _fake_vector_store()
        await store.ensure_collection("col1", 4)
        pts = [
            VectorPoint(id="a", vector=[0.0]*4, payload={"repo": "r1"}),
            VectorPoint(id="b", vector=[0.0]*4, payload={"repo": "r2"}),
        ]
        await store.upsert("col1", pts)
        results = await store.search("col1", [0.0]*4, filter_payload={"repo": "r1"})
        assert len(results) == 1
        assert results[0].id == "a"


# ── Embed service tests ────────────────────────────────────────────────────────

class TestEmbedService:
    @pytest.mark.asyncio
    async def test_embed_creates_vectors(self):
        from codeanalyzer.vector.embed_service import embed_repository

        meta = _make_meta_store()
        vector_store = _fake_vector_store()
        embedder = _fake_embedder(dim=8)
        stats = await embed_repository(PY_FIXTURE, meta, vector_store, embedder)
        assert stats.vectors_upserted > 0

    @pytest.mark.asyncio
    async def test_embed_creates_collection(self):
        from codeanalyzer.vector.embed_service import embed_repository

        meta = _make_meta_store()
        vector_store = _fake_vector_store()
        embedder = _fake_embedder(dim=8)
        stats = await embed_repository(PY_FIXTURE, meta, vector_store, embedder)
        assert await vector_store.count(stats.collection) > 0

    @pytest.mark.asyncio
    async def test_embed_is_idempotent(self):
        from codeanalyzer.vector.embed_service import embed_repository

        meta = _make_meta_store()
        vector_store = _fake_vector_store()
        embedder = _fake_embedder(dim=8)
        stats1 = await embed_repository(PY_FIXTURE, meta, vector_store, embedder)
        stats2 = await embed_repository(PY_FIXTURE, meta, vector_store, embedder)
        assert stats2.files_skipped_unchanged >= stats1.files_embedded
        assert stats2.vectors_upserted == 0

    @pytest.mark.asyncio
    async def test_secret_file_not_embedded(self):
        import shutil

        from codeanalyzer.vector.embed_service import embed_repository

        with tempfile.TemporaryDirectory() as tmpdir:
            repo = Path(tmpdir) / "repo"
            shutil.copytree(str(PY_FIXTURE), str(repo))
            (repo / "src" / ".env").write_text("SECRET_KEY=supersecret\nAPI_KEY=abc123\n")

            meta = _make_meta_store()
            vector_store = _fake_vector_store()
            embedder = _fake_embedder(dim=8)
            stats = await embed_repository(repo, meta, vector_store, embedder)
            assert stats.files_skipped_secret >= 1

    @pytest.mark.asyncio
    async def test_embed_returns_stats_repository_id(self):
        from codeanalyzer.vector.embed_service import embed_repository

        meta = _make_meta_store()
        vector_store = _fake_vector_store()
        embedder = _fake_embedder(dim=8)
        stats = await embed_repository(PY_FIXTURE, meta, vector_store, embedder)
        assert stats.repository_id.startswith("repo-")
        assert stats.collection.startswith("ca_")

    @pytest.mark.asyncio
    async def test_vector_payload_has_required_keys(self):
        from codeanalyzer.vector.embed_service import embed_repository

        meta = _make_meta_store()
        vector_store = _fake_vector_store()
        embedder = _fake_embedder(dim=8)
        stats = await embed_repository(PY_FIXTURE, meta, vector_store, embedder)
        col = stats.collection
        points = vector_store._collections.get(col, [])
        assert len(points) > 0
        for pt in points:
            payload = pt.payload
            assert "file_path" in payload
            assert "start_line" in payload
            assert "end_line" in payload
            assert "repository_id" in payload
            assert "entity_type" in payload
            # Crucially: source code text must NOT be stored
            assert "text" not in payload

    @pytest.mark.asyncio
    async def test_invalid_path_raises(self):
        from codeanalyzer.vector.embed_service import embed_repository

        meta = _make_meta_store()
        with pytest.raises(ValueError, match="Not a directory"):
            await embed_repository(Path("/no/such/path"), meta,
                                   _fake_vector_store(), _fake_embedder())


# ── Search endpoint tests ──────────────────────────────────────────────────────

class TestSearchEndpoint:
    @pytest.mark.asyncio
    async def test_search_returns_200(self, client):
        fake_embedder = _fake_embedder(dim=8)
        fake_store = _fake_vector_store()
        await fake_store.ensure_collection("ca_repo_test", 8)

        with (
            patch("codeanalyzer.api.v1.search.get_embedding_provider", return_value=fake_embedder),
            patch("codeanalyzer.api.v1.search.QdrantVectorStore", return_value=fake_store),
        ):
            # Pass ?repo= so the else branch (which calls _get_client) is never reached
            resp = await client.get("/api/v1/search?q=database+model&repo=repo-test")
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    @pytest.mark.asyncio
    async def test_search_missing_query_returns_422(self, client):
        resp = await client.get("/api/v1/search")
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_search_returns_results_from_store(self, client):
        from codeanalyzer.providers.vector_store import VectorPoint

        fake_embedder = _fake_embedder(dim=8)
        fake_store = _fake_vector_store()
        await fake_store.ensure_collection("ca_repo_test", 8)
        await fake_store.upsert("ca_repo_test", [
            VectorPoint(
                id="pt1",
                vector=[0.0] * 8,
                payload={
                    "file_path": "src/models.py",
                    "start_line": 1,
                    "end_line": 10,
                    "entity_type": "class",
                    "repository_id": "repo-test",
                    "entity_id": "e1",
                },
            )
        ])

        with (
            patch("codeanalyzer.api.v1.search.get_embedding_provider", return_value=fake_embedder),
            patch("codeanalyzer.api.v1.search.QdrantVectorStore", return_value=fake_store),
        ):
            # Pass ?repo= so we search a specific collection (no _get_client needed)
            resp = await client.get("/api/v1/search?q=user+model&repo=repo-test")

        assert resp.status_code == 200
        results = resp.json()
        assert len(results) >= 1
        assert results[0]["file_path"] == "src/models.py"

    @pytest.mark.asyncio
    async def test_search_with_repo_filter(self, client):
        fake_embedder = _fake_embedder(dim=8)
        fake_store = _fake_vector_store()
        await fake_store.ensure_collection("ca_repo_abc", 8)

        with patch("codeanalyzer.api.v1.search.get_embedding_provider", return_value=fake_embedder), \
             patch("codeanalyzer.api.v1.search.QdrantVectorStore", return_value=fake_store):
            resp = await client.get("/api/v1/search?q=foo&repo=repo-abc")
        assert resp.status_code == 200
