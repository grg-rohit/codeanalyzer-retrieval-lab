"""LLMProvider — abstract interface for language model backends.

Concrete implementations:
  - OllamaProvider   (local, codeanalyzer.llm.ollama_provider)
  - OpenRouterProvider (hosted, codeanalyzer.llm.openrouter_provider)
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any


class Message:
    """A single chat message."""

    __slots__ = ("role", "content")

    def __init__(self, role: str, content: str) -> None:
        if role not in {"system", "user", "assistant"}:
            raise ValueError(f"Invalid role: {role!r}")
        self.role = role
        self.content = content

    def to_dict(self) -> dict[str, str]:
        return {"role": self.role, "content": self.content}


class LLMResponse:
    """A complete (non-streaming) response from an LLM."""

    __slots__ = ("content", "model", "usage", "raw")

    def __init__(
        self,
        content: str,
        model: str,
        usage: dict[str, int] | None = None,
        raw: Any = None,
    ) -> None:
        self.content = content
        self.model = model
        self.usage: dict[str, int] = usage or {}
        self.raw = raw


class LLMProvider(ABC):
    """Abstract base class for all LLM backends.

    Implementations must be safe to call concurrently and must never log
    source-code content or secret values.
    """

    # Human-readable name used in health checks and logs
    name: str = "base"

    @abstractmethod
    async def complete(
        self,
        prompt: str,
        *,
        model: str | None = None,
        max_tokens: int = 2048,
        temperature: float = 0.2,
        stop: list[str] | None = None,
    ) -> LLMResponse:
        """Return a single completion for *prompt*."""

    @abstractmethod
    async def chat(
        self,
        messages: list[Message],
        *,
        model: str | None = None,
        max_tokens: int = 2048,
        temperature: float = 0.2,
    ) -> LLMResponse:
        """Return a single chat completion for a list of *messages*."""

    @abstractmethod
    def stream(
        self,
        messages: list[Message],
        *,
        model: str | None = None,
        max_tokens: int = 2048,
        temperature: float = 0.2,
    ) -> AsyncIterator[str]:
        """Yield text chunks from a streaming chat completion."""

    @abstractmethod
    async def is_available(self) -> bool:
        """Return True if this provider is reachable right now."""
