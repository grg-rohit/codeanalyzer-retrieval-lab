"""EmbeddingProvider — abstract interface for text embedding backends.

Concrete implementations:
  - LocalEmbedder       (sentence-transformers, codeanalyzer.embeddings.local_embedder)
  - OpenRouterEmbedder  (hosted API, codeanalyzer.embeddings.openrouter_embedder)
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class EmbeddingProvider(ABC):
    """Abstract base class for all embedding backends.

    All implementations must produce vectors of a fixed, declared dimension.
    Chunks must be redacted of secrets before being passed to any hosted
    implementation.
    """

    # Human-readable name used in health checks and logs
    name: str = "base"

    @property
    @abstractmethod
    def dimension(self) -> int:
        """Dimensionality of the vectors produced by this provider."""

    @abstractmethod
    async def embed_text(self, text: str) -> list[float]:
        """Return a single embedding vector for *text*.

        Args:
            text: Plain text to embed.  Must not contain secrets.

        Returns:
            A list of floats of length ``self.dimension``.
        """

    @abstractmethod
    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Return embedding vectors for a batch of texts.

        Args:
            texts: List of plain texts.  None of them must contain secrets.

        Returns:
            A list of vectors, one per input text, each of length
            ``self.dimension``.
        """

    @abstractmethod
    async def is_available(self) -> bool:
        """Return True if this provider is reachable right now."""
