"""OpenRouterEmbedder — hosted embedding via OpenRouter API.

Security:
- The API key is read from settings and never logged.
- Source code must be redacted of secrets before being passed here.
- Falls back to LocalEmbedder on any HTTP error (4xx/5xx).
"""

from __future__ import annotations

import structlog

from codeanalyzer.providers.embedding import EmbeddingProvider

logger = structlog.get_logger(__name__)

_OPENROUTER_EMBED_PATH = "/embeddings"


class OpenRouterEmbedder(EmbeddingProvider):
    """Embedding provider backed by OpenRouter's embedding endpoint."""

    name = "openrouter"

    def __init__(
        self,
        api_key: str = "",
        base_url: str = "",
        model: str = "openai/text-embedding-3-small",
        dimension: int = 1536,
        fallback: EmbeddingProvider | None = None,
    ) -> None:
        from codeanalyzer.config import get_settings

        settings = get_settings()
        self._api_key = api_key or settings.openrouter_api_key
        self._base_url = (base_url or settings.openrouter_base_url).rstrip("/")
        self._model = model
        self._dim = dimension
        self._fallback = fallback

    @property
    def dimension(self) -> int:
        return self._dim

    async def embed_text(self, text: str) -> list[float]:
        results = await self.embed_batch([text])
        return results[0]

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if not self._api_key:
            if self._fallback:
                return await self._fallback.embed_batch(texts)
            raise RuntimeError("OPENROUTER_API_KEY is not set and no fallback configured")

        import httpx

        url = f"{self._base_url}{_OPENROUTER_EMBED_PATH}"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {"model": self._model, "input": texts}

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            # OpenAI-compatible response format
            return [item["embedding"] for item in data["data"]]
        except Exception as exc:
            logger.warning(
                "openrouter_embed_failed",
                error=type(exc).__name__,
                # never log the message — may contain key fragments
            )
            if self._fallback:
                logger.info("falling back to local embedder")
                return await self._fallback.embed_batch(texts)
            raise

    async def is_available(self) -> bool:
        return bool(self._api_key)
