"""Embedding provider factory.

Selection:
  RUNTIME_MODE=local   → LocalEmbedder
  RUNTIME_MODE=cloud   → OpenRouterEmbedder (fallback: LocalEmbedder)
  RUNTIME_MODE=hybrid  → OpenRouterEmbedder (fallback: LocalEmbedder)
  RUNTIME_MODE=auto    → OpenRouterEmbedder if key set, else LocalEmbedder
"""

from __future__ import annotations

import structlog

from codeanalyzer.config import RuntimeMode, get_settings
from codeanalyzer.providers.embedding import EmbeddingProvider

logger = structlog.get_logger(__name__)


def get_embedding_provider(*, force_local: bool = False) -> EmbeddingProvider:
    """Return the configured embedding provider.

    Args:
        force_local: Always return LocalEmbedder (used in tests).
    """
    if force_local:
        return _make_local()

    settings = get_settings()
    mode = settings.runtime_mode

    if mode == RuntimeMode.LOCAL:
        logger.debug("embedding_provider selected", backend="local")
        return _make_local()

    # cloud, hybrid, auto — use OpenRouter when key is set, else local
    if settings.openrouter_api_key:
        logger.debug("embedding_provider selected", backend="openrouter")
        return _make_openrouter()

    logger.debug("embedding_provider selected", backend="local", reason="no api key")
    return _make_local()


def _make_local() -> EmbeddingProvider:
    from codeanalyzer.embeddings.local_embedder import LocalEmbedder

    return LocalEmbedder()


def _make_openrouter() -> EmbeddingProvider:
    from codeanalyzer.embeddings.local_embedder import LocalEmbedder
    from codeanalyzer.embeddings.openrouter_embedder import OpenRouterEmbedder

    return OpenRouterEmbedder(fallback=LocalEmbedder())
