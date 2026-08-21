"""FileStorageProvider — abstract interface for file / blob storage backends.

Concrete implementations:
  - LocalFileStorageProvider  (local filesystem, codeanalyzer.storage.local_storage)
  - S3FileStorageProvider     (S3-compatible,    codeanalyzer.storage.s3_storage)

Security contract:
  - Raw source code must never be uploaded unless UPLOAD_POLICY=approved-source.
  - All secrets must be redacted before any file is stored remotely.
  - Local storage is always bound to the configured data directory.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class FileStorageProvider(ABC):
    """Abstract base class for file / blob storage backends."""

    name: str = "base"

    @abstractmethod
    async def write(
        self, key: str, data: bytes, *, content_type: str = "application/octet-stream"
    ) -> str:
        """Write *data* under *key* and return the canonical storage URI."""

    @abstractmethod
    async def read(self, key: str) -> bytes:
        """Read and return the bytes stored under *key*.

        Raises:
            FileNotFoundError: If *key* does not exist.
        """

    @abstractmethod
    async def delete(self, key: str) -> None:
        """Delete the object at *key*.  No-op if it does not exist."""

    @abstractmethod
    async def exists(self, key: str) -> bool:
        """Return True if *key* exists in storage."""

    @abstractmethod
    async def list_keys(self, prefix: str = "", *, limit: int = 1000) -> list[str]:
        """Return up to *limit* keys that start with *prefix*."""

    @abstractmethod
    async def is_available(self) -> bool:
        """Return True if the backing storage is reachable."""
