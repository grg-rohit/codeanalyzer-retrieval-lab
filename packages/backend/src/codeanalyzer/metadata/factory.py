"""MetadataStore factory — returns the correct MetadataStore for RUNTIME_MODE.

Selection logic (matches the RUNTIME_MODE table in docs/architecture.md):
  RUNTIME_MODE=local / auto  -> SQLiteMetadataStore
  RUNTIME_MODE=cloud / hybrid -> PostgresMetadataStore

The returned store is NOT yet initialized — call store.initialize() before use.
"""

from __future__ import annotations

import structlog

from codeanalyzer.config import RuntimeMode, get_settings
from codeanalyzer.providers.metadata_store import MetadataStore

logger = structlog.get_logger(__name__)


def get_metadata_store(*, force_sqlite: bool = False) -> MetadataStore:
    """Return the appropriate MetadataStore for the current configuration.

    Args:
        force_sqlite: When True, always return SQLiteMetadataStore regardless
                      of mode. Used in tests and CLI local commands.
    """
    if force_sqlite:
        return _make_sqlite()

    settings = get_settings()
    mode = settings.runtime_mode

    if mode in (RuntimeMode.CLOUD, RuntimeMode.HYBRID):
        logger.debug("metadata_store selected", backend="postgres", mode=mode.value)
        return _make_postgres()

    logger.debug("metadata_store selected", backend="sqlite", mode=mode.value)
    return _make_sqlite()


def _make_sqlite() -> MetadataStore:
    from codeanalyzer.metadata.sqlite_store import SQLiteMetadataStore

    return SQLiteMetadataStore()


def _make_postgres() -> MetadataStore:
    from codeanalyzer.metadata.postgres_store import PostgresMetadataStore

    return PostgresMetadataStore()
