"""LLM provider factory with fallback chain.

Selection:
  RUNTIME_MODE=local   → OllamaProvider
  RUNTIME_MODE=cloud   → OpenRouterProvider (fallback: OllamaProvider)
  RUNTIME_MODE=hybrid  → OpenRouterProvider (fallback: OllamaProvider)
  RUNTIME_MODE=auto    → OpenRouterProvider if key set (fallback: Ollama), else Ollama
"""

from __future__ import annotations

import structlog

from codeanalyzer.config import RuntimeMode, get_settings
from codeanalyzer.providers.llm import LLMProvider

logger = structlog.get_logger(__name__)


def get_llm_provider(*, force_local: bool = False) -> LLMProvider:
    """Return the configured LLM provider with automatic fallback.

    Args:
        force_local: Always return OllamaProvider (used in tests).
    """
    if force_local:
        return _make_ollama()

    settings = get_settings()
    mode = settings.runtime_mode

    if mode == RuntimeMode.LOCAL:
        logger.debug("llm_provider selected", backend="ollama")
        return _make_ollama()

    if settings.openrouter_api_key:
        logger.debug("llm_provider selected", backend="openrouter", fallback="ollama")
        return _make_openrouter(fallback=_make_ollama())

    logger.debug("llm_provider selected", backend="ollama", reason="no api key")
    return _make_ollama()


def _make_ollama() -> LLMProvider:
    from codeanalyzer.llm.ollama_provider import OllamaProvider

    return OllamaProvider()


def _make_openrouter(fallback: LLMProvider | None = None) -> LLMProvider:
    from codeanalyzer.llm.openrouter_provider import OpenRouterProvider

    return OpenRouterProvider(fallback=fallback)
