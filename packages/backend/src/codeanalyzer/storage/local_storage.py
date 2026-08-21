"""LocalFileStorageProvider — local filesystem implementation.

Stores files under a configured base directory.  Keys are treated as
relative paths within that directory.

Security:
  - All keys are normalized and confined to the base directory
    (no path traversal via ``../`` sequences).
  - No source code is stored here unless explicitly written by callers
    that have already applied the upload policy check.
  - The base directory is always bound to the host's local filesystem.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import structlog

from codeanalyzer.providers.file_storage import FileStorageProvider

logger = structlog.get_logger(__name__)


class LocalFileStorageProvider(FileStorageProvider):
    """FileStorageProvider backed by the local filesystem."""

    name = "local_fs"

    def __init__(self, base_dir: str = "") -> None:
        if not base_dir:
            from codeanalyzer.config import get_settings
            base_dir = str(Path(get_settings().sqlite_path).parent / "files")
        self._base = Path(base_dir).resolve()
        self._base.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, key: str) -> Path:
        """Resolve *key* to an absolute path inside *self._base*.

        Raises ValueError if the resolved path escapes the base directory.
        """
        target = (self._base / key).resolve()
        if not str(target).startswith(str(self._base)):
            raise ValueError(f"Key '{key}' escapes storage directory (path traversal blocked)")
        return target

    async def write(
        self, key: str, data: bytes, *, content_type: str = "application/octet-stream"
    ) -> str:
        path = self._safe_path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, path.write_bytes, data)
        uri = f"file://{path}"
        logger.debug("storage_write", key=key, size=len(data))
        return uri

    async def read(self, key: str) -> bytes:
        path = self._safe_path(key)
        if not path.exists():
            raise FileNotFoundError(f"Key not found: {key!r}")
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, path.read_bytes)

    async def delete(self, key: str) -> None:
        path = self._safe_path(key)
        if path.exists():
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, path.unlink)

    async def exists(self, key: str) -> bool:
        return self._safe_path(key).exists()

    async def list_keys(self, prefix: str = "", *, limit: int = 1000) -> list[str]:
        base = self._base
        results: list[str] = []
        for p in sorted(base.rglob("*")):
            if not p.is_file():
                continue
            rel = str(p.relative_to(base))
            if not prefix or rel.startswith(prefix):
                results.append(rel)
            if len(results) >= limit:
                break
        return results

    async def is_available(self) -> bool:
        return self._base.is_dir()
