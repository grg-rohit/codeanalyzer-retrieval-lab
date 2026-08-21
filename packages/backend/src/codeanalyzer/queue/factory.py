"""Queue provider factory.

Selection (mirrors graph/factory.py's RUNTIME_MODE pattern):
  RUNTIME_MODE=local   → InlineQueueProvider (always)
  RUNTIME_MODE=cloud   → RedisQueueProvider  (always)
  RUNTIME_MODE=hybrid  → RedisQueueProvider  (Redis available) / Inline (fallback)
  RUNTIME_MODE=auto    → RedisQueueProvider if REDIS_URL is set, else Inline
"""

from __future__ import annotations

import structlog

from codeanalyzer.config import RuntimeMode, get_settings
from codeanalyzer.providers.queue import QueueProvider

logger = structlog.get_logger(__name__)

_instance: QueueProvider | None = None


def get_queue_provider(*, force_inline: bool = False) -> QueueProvider:
    """Return the configured queue provider (singleton per process)."""
    global _instance
    if force_inline:
        return _make_inline()
    if _instance is None:
        settings = get_settings()
        mode = settings.runtime_mode

        if mode == RuntimeMode.LOCAL:
            _instance = _make_inline()
        elif mode == RuntimeMode.CLOUD:
            _instance = _make_redis()
        else:
            # Hybrid/Auto — use Redis when configured, fall back to inline
            if settings.redis_url:
                logger.info("queue_provider selected", backend="redis", mode=mode.value)
                _instance = _make_redis()
            else:
                logger.info("queue_provider selected", backend="inline", mode=mode.value)
                _instance = _make_inline()
    return _instance


def reset_queue_provider() -> None:
    """Force a new provider to be created on next use — used in tests."""
    global _instance
    _instance = None


def _make_inline() -> QueueProvider:
    from codeanalyzer.queue.inline_queue import InlineQueueProvider
    return InlineQueueProvider()


def _make_redis() -> QueueProvider:
    from codeanalyzer.queue.redis_queue import RedisQueueProvider

    settings = get_settings()
    return RedisQueueProvider(url=settings.redis_url)
