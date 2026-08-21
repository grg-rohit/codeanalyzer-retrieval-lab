"""LocalEmbedder — sentence-transformers embedding provider.

The model is loaded lazily on first use and cached for the process lifetime.
The model files are downloaded into the Docker volume ``models_data`` on first
run; subsequent runs use the cached files.

Security: text passed here must already be secret-free.  This class never
logs input text.
"""

from __future__ import annotations

from typing import Any

import structlog

from codeanalyzer.providers.embedding import EmbeddingProvider

logger = structlog.get_logger(__name__)

_DEFAULT_MODEL = "all-MiniLM-L6-v2"
_DEFAULT_DIM = 384


class LocalEmbedder(EmbeddingProvider):
    """sentence-transformers embedding provider (CPU or GPU)."""

    name = "local"

    def __init__(self, model_name: str = "", dimension: int = 0) -> None:
        from codeanalyzer.config import get_settings

        settings = get_settings()
        self._model_name = model_name or settings.embedding_model or _DEFAULT_MODEL
        self._dim = dimension or settings.embedding_dimension or _DEFAULT_DIM
        self._model: Any | None = None

    @property
    def dimension(self) -> int:
        return self._dim

    def _get_model(self) -> Any:
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer

                logger.info("loading embedding model", model=self._model_name)
                self._model = SentenceTransformer(self._model_name)
            except ImportError as exc:
                raise RuntimeError(
                    "sentence-transformers is not installed. "
                    "Install it with: pip install sentence-transformers"
                ) from exc
        return self._model

    async def embed_text(self, text: str) -> list[float]:
        import asyncio

        model = self._get_model()
        loop = asyncio.get_event_loop()
        # Run CPU-bound inference in a thread pool so the event loop stays free
        result: list[float] = await loop.run_in_executor(
            None, lambda: model.encode([text], normalize_embeddings=True)[0].tolist()
        )
        return result

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        import asyncio

        if not texts:
            return []
        model = self._get_model()
        loop = asyncio.get_event_loop()
        results: list[list[float]] = await loop.run_in_executor(
            None,
            lambda: [v.tolist() for v in model.encode(texts, normalize_embeddings=True)],
        )
        return results

    async def is_available(self) -> bool:
        try:
            from sentence_transformers import SentenceTransformer  # noqa: F401

            return True
        except ImportError:
            return False
