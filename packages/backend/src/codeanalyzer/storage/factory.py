"""File storage provider factory.

Selection:
  RUNTIME_MODE=local   → LocalFileStorageProvider
  RUNTIME_MODE=cloud   → LocalFileStorageProvider (S3 added in Phase 10)
  All modes            → LocalFileStorageProvider (default until S3 implemented)
"""

from __future__ import annotations

import structlog

from codeanalyzer.providers.file_storage import FileStorageProvider

logger = structlog.get_logger(__name__)


def get_file_storage_provider(*, force_local: bool = False) -> FileStorageProvider:
    """Return the configured file storage provider."""
    from codeanalyzer.storage.local_storage import LocalFileStorageProvider
    logger.debug("file_storage_provider selected", backend="local_fs")
    return LocalFileStorageProvider()
