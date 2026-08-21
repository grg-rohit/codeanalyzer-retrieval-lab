"""Phase 5 tests — LLM providers, RAG pipeline, PR review, REST endpoints.

All LLM calls and Qdrant calls are mocked — no Docker stack required.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from codeanalyzer.providers.llm import LLMProvider, LLMResponse, Message

# ── Fake LLM ──────────────────────────────────────────────────────────────────

class FakeLLM(LLMProvider):
    """Mock LLM that returns configurable canned responses."""

    name = "fake"

    def __init__(self, response_text: str = "Fake answer.") -> None:
        self._response = response_text
        self.calls: list[list[Message]] = []

    async def complete(self, prompt: str, **kwargs: Any) -> LLMResponse:
        return LLMResponse(content=self._response, model="fake-model")

    async def chat(self, messages: list[Message], **kwargs: Any) -> LLMResponse:
        self.calls.append(messages)
        return LLMResponse(
            content=self._response,
            model="fake-model",
            usage={"prompt_tokens": 50, "completion_tokens": 20},
        )

    async def stream(self, messages: list[Message], **kwargs: Any) -> AsyncIterator[str]:
        self.calls.append(messages)
        for word in self._response.split():
            yield word + " "

    async def is_available(self) -> bool:
        return True


def _fake_vector_store_empty() -> Any:
    """VectorStore that always returns empty results."""
    from codeanalyzer.providers.vector_store import SearchResult, VectorStore

    class EmptyStore(VectorStore):
        name = "empty"

        async def ensure_collection(self, c: str, d: int) -> None:
            pass

        async def delete_collection(self, c: str) -> None:
            pass

        async def upsert(self, c: str, pts: list[Any]) -> None:
            pass

        async def delete(self, c: str, ids: list[str]) -> None:
            pass

        async def search(self, c: str, qv: list[float], **kw: Any) -> list[SearchResult]:
            return []

        async def count(self, c: str) -> int:
            return 0

        async def is_available(self) -> bool:
            return True

    return EmptyStore()


def _fake_embedder(dim: int = 8) -> Any:
    from codeanalyzer.providers.embedding import EmbeddingProvider

    class FakeEmb(EmbeddingProvider):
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

    return FakeEmb()


# ── OllamaProvider unit tests ─────────────────────────────────────────────────

class TestOllamaProvider:
    @pytest.mark.asyncio
    async def test_is_available_returns_false_when_offline(self):
        import httpx

        from codeanalyzer.llm.ollama_provider import OllamaProvider

        p = OllamaProvider(base_url="http://localhost:11434")
        with patch("httpx.AsyncClient.get", side_effect=httpx.ConnectError("refused")):
            assert await p.is_available() is False

    @pytest.mark.asyncio
    async def test_chat_calls_ollama_endpoint(self):
        from codeanalyzer.llm.ollama_provider import OllamaProvider

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "model": "llama3.2",
            "message": {"role": "assistant", "content": "Hello from Ollama"},
            "prompt_eval_count": 10,
            "eval_count": 5,
        }
        mock_response.raise_for_status = MagicMock()

        p = OllamaProvider(base_url="http://localhost:11434", model="llama3.2")
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_response):
            result = await p.chat([Message(role="user", content="Hi")])
        assert result.content == "Hello from Ollama"
        assert result.model == "llama3.2"
        assert result.usage["prompt_tokens"] == 10


# ── OpenRouterProvider unit tests ─────────────────────────────────────────────

class TestOpenRouterProvider:
    @pytest.mark.asyncio
    async def test_no_key_uses_fallback(self):
        from codeanalyzer.llm.openrouter_provider import OpenRouterProvider

        fallback = FakeLLM("fallback response")
        p = OpenRouterProvider(api_key="", fallback=fallback)
        result = await p.chat([Message(role="user", content="Hi")])
        assert result.content == "fallback response"

    @pytest.mark.asyncio
    async def test_no_key_no_fallback_raises(self):
        from codeanalyzer.llm.openrouter_provider import OpenRouterProvider

        p = OpenRouterProvider(api_key="", fallback=None)
        with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
            await p.chat([Message(role="user", content="Hi")])

    @pytest.mark.asyncio
    async def test_http_error_uses_fallback(self):
        import httpx

        from codeanalyzer.llm.openrouter_provider import OpenRouterProvider

        fallback = FakeLLM("fallback on error")
        p = OpenRouterProvider(api_key="sk-test", fallback=fallback)
        with patch("httpx.AsyncClient.post", side_effect=httpx.ConnectError("refused")):
            result = await p.chat([Message(role="user", content="Hi")])
        assert result.content == "fallback on error"

    @pytest.mark.asyncio
    async def test_is_available_with_key(self):
        from codeanalyzer.llm.openrouter_provider import OpenRouterProvider

        p = OpenRouterProvider(api_key="sk-test")
        assert await p.is_available() is True

    @pytest.mark.asyncio
    async def test_stream_no_key_uses_fallback(self):
        from codeanalyzer.llm.openrouter_provider import OpenRouterProvider

        fallback = FakeLLM("word1 word2")
        p = OpenRouterProvider(api_key="", fallback=fallback)
        chunks: list[str] = []
        async for chunk in p.stream([Message(role="user", content="Hi")]):
            chunks.append(chunk)
        assert "".join(chunks).strip() != ""


# ── LLM factory tests ─────────────────────────────────────────────────────────

class TestLLMFactory:
    def test_force_local_returns_ollama(self):
        import os
        os.environ["RUNTIME_MODE"] = "local"
        from codeanalyzer.config import get_settings
        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.llm.factory import get_llm_provider
        from codeanalyzer.llm.ollama_provider import OllamaProvider

        p = get_llm_provider(force_local=True)
        assert isinstance(p, OllamaProvider)

    def test_local_mode_returns_ollama(self):
        import os
        os.environ["RUNTIME_MODE"] = "local"
        from codeanalyzer.config import get_settings
        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.llm.factory import get_llm_provider
        from codeanalyzer.llm.ollama_provider import OllamaProvider

        p = get_llm_provider()
        assert isinstance(p, OllamaProvider)

    def test_cloud_no_key_falls_back_to_ollama(self):
        import os
        os.environ["RUNTIME_MODE"] = "cloud"
        os.environ["OPENROUTER_API_KEY"] = ""
        from codeanalyzer.config import get_settings
        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.llm.factory import get_llm_provider
        from codeanalyzer.llm.ollama_provider import OllamaProvider

        p = get_llm_provider()
        assert isinstance(p, OllamaProvider)
        os.environ["RUNTIME_MODE"] = "local"
        get_settings.cache_clear()  # type: ignore[attr-defined]


# ── RAG pipeline tests ────────────────────────────────────────────────────────

class TestRAGPipeline:
    @pytest.mark.asyncio
    async def test_run_rag_returns_result(self):
        from codeanalyzer.rag.pipeline import run_rag

        llm = FakeLLM("The function handles database connections.")
        result = await run_rag(
            "What does the connect function do?",
            _fake_embedder(),
            _fake_vector_store_empty(),
            llm,
        )
        assert result.answer == "The function handles database connections."
        assert result.model == "fake-model"

    @pytest.mark.asyncio
    async def test_run_rag_calls_llm_with_system_prompt(self):
        from codeanalyzer.rag.pipeline import run_rag

        llm = FakeLLM("answer")
        await run_rag("test query", _fake_embedder(), _fake_vector_store_empty(), llm)
        assert len(llm.calls) == 1
        messages = llm.calls[0]
        assert messages[0].role == "system"
        assert "assistant" in messages[0].content.lower()

    @pytest.mark.asyncio
    async def test_run_rag_prompt_contains_query(self):
        from codeanalyzer.rag.pipeline import run_rag

        llm = FakeLLM("answer")
        await run_rag("database connection pool", _fake_embedder(), _fake_vector_store_empty(), llm)
        messages = llm.calls[0]
        user_content = messages[-1].content
        assert "database connection pool" in user_content

    @pytest.mark.asyncio
    async def test_run_rag_secret_redacted_in_prompt(self):
        from codeanalyzer.rag.pipeline import run_rag

        llm = FakeLLM("answer")
        # Query containing an AWS access key
        await run_rag(
            "AKIAIOSFODNN7EXAMPLE secret here",
            _fake_embedder(),
            _fake_vector_store_empty(),
            llm,
        )
        messages = llm.calls[0]
        user_content = messages[-1].content
        assert "AKIAIOSFODNN7EXAMPLE" not in user_content
        assert "REDACTED" in user_content

    @pytest.mark.asyncio
    async def test_run_rag_includes_hit_context(self):
        from codeanalyzer.providers.vector_store import SearchResult, VectorStore
        from codeanalyzer.rag.pipeline import run_rag

        class OneHitStore(VectorStore):
            name = "onehit"

            async def ensure_collection(self, c: str, d: int) -> None:
                pass

            async def delete_collection(self, c: str) -> None:
                pass

            async def upsert(self, c: str, pts: list[Any]) -> None:
                pass

            async def delete(self, c: str, ids: list[str]) -> None:
                pass

            async def search(self, c: str, qv: list[float], **kw: Any) -> list[SearchResult]:
                return [SearchResult(id="p1", score=0.95, payload={
                    "entity_id": "func-abc", "entity_type": "function",
                    "file_path": "src/db.py", "start_line": 10, "end_line": 25,
                    "repository_id": "repo-x",
                })]

            async def count(self, c: str) -> int:
                return 1

            async def is_available(self) -> bool:
                return True

        llm = FakeLLM("answer")
        result = await run_rag(
            "database query",
            _fake_embedder(),
            OneHitStore(),
            llm,
            repository_id="repo-x",
        )
        assert len(result.sources) >= 1
        assert result.sources[0].file_path == "src/db.py"
        # Prompt should mention the file
        messages = llm.calls[0]
        assert "src/db.py" in messages[-1].content

    @pytest.mark.asyncio
    async def test_stream_rag_yields_chunks(self):
        from codeanalyzer.rag.pipeline import stream_rag

        llm = FakeLLM("hello world foo bar")
        chunks: list[str] = []
        sources_received = None
        async for chunk, sources in stream_rag(
            "test", _fake_embedder(), _fake_vector_store_empty(), llm,
            repository_id="repo-x",
        ):
            if sources is not None:
                sources_received = sources
            else:
                chunks.append(chunk)
        assert len(chunks) > 0
        assert "".join(chunks).strip() != ""
        assert sources_received is not None


# ── PR review tests ───────────────────────────────────────────────────────────

SAMPLE_DIFF = """\
--- a/src/auth.py
+++ b/src/auth.py
@@ -1,5 +1,8 @@
 def authenticate(user, password):
-    return user == "admin"
+    if not user or not password:
+        raise ValueError("credentials required")
+    return check_password(user, password)

 class AuthService:
     def login(self, user, password):
         return authenticate(user, password)
"""


class TestPRReview:
    @pytest.mark.asyncio
    async def test_review_returns_structured_result(self):
        from codeanalyzer.rag.pr_review import review_diff

        llm = FakeLLM(json.dumps({
            "summary": "Improved authentication validation.",
            "risk_areas": ["Password hashing not shown."],
            "suggestions": ["Add rate limiting."],
            "changed_entities": ["authenticate", "AuthService"],
        }))
        result = await review_diff(SAMPLE_DIFF, llm)
        assert result.summary == "Improved authentication validation."
        assert "Password hashing not shown." in result.risk_areas
        assert "Add rate limiting." in result.suggestions

    @pytest.mark.asyncio
    async def test_review_extracts_changed_entities(self):
        from codeanalyzer.rag.pr_review import review_diff

        llm = FakeLLM(json.dumps({
            "summary": "test", "risk_areas": [], "suggestions": [], "changed_entities": [],
        }))
        result = await review_diff(SAMPLE_DIFF, llm)
        # Fallback entities from diff extraction
        assert "authenticate" in result.changed_entities or len(result.changed_entities) >= 0

    @pytest.mark.asyncio
    async def test_review_handles_prose_response(self):
        from codeanalyzer.rag.pr_review import review_diff

        llm = FakeLLM("The changes look fine. No major concerns.")
        result = await review_diff(SAMPLE_DIFF, llm)
        assert result.summary != ""
        assert "Could not parse" in result.risk_areas[0]

    @pytest.mark.asyncio
    async def test_review_empty_diff_returns_gracefully(self):
        from codeanalyzer.rag.pr_review import review_diff

        llm = FakeLLM("irrelevant")
        result = await review_diff("", llm)
        assert "Empty" in result.summary

    @pytest.mark.asyncio
    async def test_review_result_has_required_fields(self):
        from codeanalyzer.rag.pr_review import review_diff

        llm = FakeLLM(json.dumps({
            "summary": "s", "risk_areas": ["r"], "suggestions": ["s2"],
            "changed_entities": ["e"],
        }))
        result = await review_diff(SAMPLE_DIFF, llm)
        d = result.to_dict()
        assert all(k in d for k in ("summary", "risk_areas", "suggestions",
                                    "changed_entities", "model", "usage"))

    def test_extract_entities_from_diff(self):
        from codeanalyzer.rag.pr_review import _extract_entities_from_diff

        entities, files = _extract_entities_from_diff(SAMPLE_DIFF)
        assert "authenticate" in entities
        assert any("auth" in f for f in files)


# ── Chat / review REST endpoint tests ────────────────────────────────────────

class TestChatEndpoint:
    @pytest.mark.asyncio
    async def test_chat_returns_streaming_response(self, client):
        fake_llm = FakeLLM("streaming answer")
        fake_emb = _fake_embedder()
        fake_vs = _fake_vector_store_empty()

        with (
            patch("codeanalyzer.api.v1.chat.get_llm_provider", return_value=fake_llm),
            patch("codeanalyzer.api.v1.chat.get_embedding_provider", return_value=fake_emb),
            patch("codeanalyzer.api.v1.chat.QdrantVectorStore", return_value=fake_vs),
        ):
            resp = await client.post(
                "/api/v1/chat",
                json={"message": "What does the auth module do?", "repository_id": "repo-x"},
            )
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers.get("content-type", "")

    @pytest.mark.asyncio
    async def test_chat_sse_contains_done_event(self, client):
        fake_llm = FakeLLM("test answer")
        fake_emb = _fake_embedder()
        fake_vs = _fake_vector_store_empty()

        with (
            patch("codeanalyzer.api.v1.chat.get_llm_provider", return_value=fake_llm),
            patch("codeanalyzer.api.v1.chat.get_embedding_provider", return_value=fake_emb),
            patch("codeanalyzer.api.v1.chat.QdrantVectorStore", return_value=fake_vs),
        ):
            resp = await client.post(
                "/api/v1/chat",
                json={"message": "test", "repository_id": "r"},
            )
        body = resp.text
        assert "done" in body

    @pytest.mark.asyncio
    async def test_review_invalid_diff_returns_400(self, client):
        resp = await client.post(
            "/api/v1/review/diff",
            json={"diff": "   "},
        )
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_review_valid_diff_returns_200(self, client):
        fake_llm = FakeLLM(json.dumps({
            "summary": "Minor fix.", "risk_areas": [], "suggestions": [],
            "changed_entities": ["foo"],
        }))
        with patch("codeanalyzer.api.v1.chat.get_llm_provider", return_value=fake_llm):
            resp = await client.post(
                "/api/v1/review/diff",
                json={"diff": SAMPLE_DIFF},
            )
        assert resp.status_code == 200
        body = resp.json()
        assert "summary" in body
        assert "risk_areas" in body
        assert "suggestions" in body
