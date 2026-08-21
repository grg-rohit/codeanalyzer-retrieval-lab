"""Incremental file scanner.

Walks a repository directory, hashes each file with SHA-256, skips files
whose hash has not changed since the last scan, and persists entity records
to the MetadataStore.

Security rules enforced here:
- Secret files are flagged and not stored (content never persisted).
- Binary files are recorded but content is not hashed or stored.
- No subprocess execution of repository code.
- Scanner is strictly read-only on the repository.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

import structlog

from codeanalyzer.config import get_settings
from codeanalyzer.providers.metadata_store import MetadataStore
from codeanalyzer.scanner.secrets import is_secret_file, is_secret_filename

logger = structlog.get_logger(__name__)

_BINARY_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".bmp",
        ".tiff",
        ".pdf",
        ".doc",
        ".docx",
        ".xls",
        ".xlsx",
        ".ppt",
        ".pptx",
        ".zip",
        ".tar",
        ".gz",
        ".bz2",
        ".xz",
        ".7z",
        ".rar",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".whl",
        ".egg",
        ".pyc",
        ".pyo",
        ".class",
        ".jar",
        ".mp3",
        ".mp4",
        ".avi",
        ".mov",
        ".mkv",
        ".db",
        ".sqlite",
        ".sqlite3",
        ".ttf",
        ".otf",
        ".woff",
        ".woff2",
    }
)

_SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        "__pycache__",
        ".venv",
        "venv",
        "node_modules",
        ".next",
        "dist",
        "build",
        ".mypy_cache",
        ".ruff_cache",
        ".pytest_cache",
        "htmlcov",
        ".tox",
    }
)

_LANGUAGE_MAP: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".java": "java",
    ".go": "go",
    ".rb": "ruby",
    ".rs": "rust",
    ".cs": "csharp",
    ".cpp": "cpp",
    ".cxx": "cpp",
    ".cc": "cpp",
    ".c": "c",
    ".h": "c",
    ".php": "php",
    ".swift": "swift",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".sql": "sql",
    ".sh": "bash",
    ".bash": "bash",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".json": "json",
    ".toml": "toml",
    ".md": "markdown",
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".scss": "scss",
}


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _repo_id(repo_path: Path) -> str:
    return "repo-" + _sha256(str(repo_path.resolve()).encode())[:16]


def _file_id(file_path: Path, repo_root: Path) -> str:
    key = f"{repo_root!s}::{file_path.relative_to(repo_root)!s}"
    return "file-" + _sha256(key.encode())[:24]


def _dir_id(dir_path: Path, repo_root: Path) -> str:
    rel = str(dir_path.relative_to(repo_root)) if dir_path != repo_root else "."
    key = f"{repo_root!s}::dir::{rel}"
    return "dir-" + _sha256(key.encode())[:24]


def _detect_language(path: Path) -> str | None:
    return _LANGUAGE_MAP.get(path.suffix.lower())


def _walk(root: Path, exclude_patterns: list[str]) -> list[Path]:
    """Return sorted list of non-excluded files under *root*.

    Secret-named files (e.g. .env, *.pem) are always included so the scanner
    can count and classify them — they are NOT filtered out here.
    """
    from codeanalyzer.scanner.secrets import SECRET_FILENAME_PATTERNS

    files: list[Path] = []
    for item in sorted(root.rglob("*")):
        if not item.is_file():
            continue
        parts = item.relative_to(root).parts
        skip = False
        for part in parts[:-1]:
            if part in _SKIP_DIRS:
                skip = True
                break
            for pat in exclude_patterns:
                if fnmatch(part, pat):
                    skip = True
                    break
            if skip:
                break
        if skip:
            continue
        # Never apply exclude_patterns to secret-named files — the scanner
        # handles them explicitly so they are counted correctly.
        from fnmatch import fnmatch as _fnmatch

        is_secret_name = any(_fnmatch(item.name, p) for p in SECRET_FILENAME_PATTERNS)
        if not is_secret_name:
            for pat in exclude_patterns:
                if fnmatch(item.name, pat):
                    skip = True
                    break
        if not skip:
            files.append(item)
    return files


@dataclass
class ScanStats:
    repository_id: str = ""
    total_files: int = 0
    new_files: int = 0
    updated_files: int = 0
    skipped_unchanged: int = 0
    skipped_secret: int = 0
    skipped_binary: int = 0
    errors: int = 0
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if k != "extra"}


async def scan_repository(
    repo_path: Path,
    store: MetadataStore,
    *,
    branch: str = "main",
    commit_hash: str = "",
    extra_exclude: list[str] | None = None,
    tenant_id: str | None = None,
) -> ScanStats:
    """Scan *repo_path* and upsert entity records into *store*.

    Returns a ScanStats summary. Safe to call multiple times; unchanged
    files are detected via content-hash and skipped.
    """
    settings = get_settings()
    exclude = settings.scan_exclude_patterns + (extra_exclude or [])

    repo_path = repo_path.resolve()
    if not repo_path.is_dir():
        raise ValueError(f"Not a directory: {repo_path}")

    await store.initialize()

    repository_id = _repo_id(repo_path)
    stats = ScanStats(repository_id=repository_id)

    # Upsert repository entity
    await store.upsert_entity(
        "repository",
        repository_id,
        {
            "repository_id": repository_id,
            "branch": branch,
            "commit_hash": commit_hash,
            "content_hash": _sha256(str(repo_path).encode()),
            "name": repo_path.name,
            "path": str(repo_path),
            "default_branch": branch,
        },
        tenant_id=tenant_id,
    )

    seen_dirs: set[str] = set()

    for file_path in _walk(repo_path, exclude):
        stats.total_files += 1

        # 1. Secret filename check — skip immediately, no content read
        if is_secret_filename(file_path):
            stats.skipped_secret += 1
            logger.debug("secret filename skipped", path=str(file_path.relative_to(repo_path)))
            continue

        # 2. Upsert parent directory entities (fire-and-forget, deduped)
        await _ensure_dirs(
            file_path.parent, repo_path, repository_id, branch, commit_hash, seen_dirs, store,
            tenant_id=tenant_id,
        )

        # 3. Binary files — record without content
        if file_path.suffix.lower() in _BINARY_EXTENSIONS:
            stats.skipped_binary += 1
            fid = _file_id(file_path, repo_path)
            await store.upsert_entity(
                "file",
                fid,
                {
                    "repository_id": repository_id,
                    "branch": branch,
                    "commit_hash": commit_hash,
                    "content_hash": "",
                    "path": str(file_path.relative_to(repo_path)),
                    "language": None,
                    "size_bytes": file_path.stat().st_size,
                    "is_binary": 1,
                    "is_secret": 0,
                },
                tenant_id=tenant_id,
            )
            continue

        # 4. Read bytes
        try:
            raw = file_path.read_bytes()
        except OSError as exc:
            logger.warning("read error", path=str(file_path), error=str(exc))
            stats.errors += 1
            continue

        content_hash = _sha256(raw)
        fid = _file_id(file_path, repo_path)

        # 5. Incremental skip — same hash as stored
        if await store.get_content_hash("file", fid, tenant_id=tenant_id) == content_hash:
            stats.skipped_unchanged += 1
            continue

        # 6. Content-level secret scan
        text_content = raw.decode("utf-8", errors="replace")
        is_secret, reasons = is_secret_file(file_path, content=text_content)
        if is_secret:
            stats.skipped_secret += 1
            logger.info(
                "secret content detected",
                path=str(file_path.relative_to(repo_path)),
                reasons=reasons,
            )
            await store.upsert_entity(
                "file",
                fid,
                {
                    "repository_id": repository_id,
                    "branch": branch,
                    "commit_hash": commit_hash,
                    "content_hash": content_hash,
                    "path": str(file_path.relative_to(repo_path)),
                    "language": _detect_language(file_path),
                    "size_bytes": file_path.stat().st_size,
                    "is_binary": 0,
                    "is_secret": 1,
                },
                tenant_id=tenant_id,
            )
            continue

        # 7. Normal file upsert
        stored = await store.get_content_hash("file", fid, tenant_id=tenant_id)
        await store.upsert_entity(
            "file",
            fid,
            {
                "repository_id": repository_id,
                "branch": branch,
                "commit_hash": commit_hash,
                "content_hash": content_hash,
                "path": str(file_path.relative_to(repo_path)),
                "language": _detect_language(file_path),
                "size_bytes": file_path.stat().st_size,
                "is_binary": 0,
                "is_secret": 0,
            },
            tenant_id=tenant_id,
        )
        if stored is None:
            stats.new_files += 1
        else:
            stats.updated_files += 1

    logger.info(
        "scan complete",
        repository_id=repository_id,
        total=stats.total_files,
        new=stats.new_files,
        updated=stats.updated_files,
        unchanged=stats.skipped_unchanged,
        secrets=stats.skipped_secret,
        binary=stats.skipped_binary,
        errors=stats.errors,
    )
    return stats


async def _ensure_dirs(
    dir_path: Path,
    repo_root: Path,
    repository_id: str,
    branch: str,
    commit_hash: str,
    seen: set[str],
    store: MetadataStore,
    *,
    tenant_id: str | None = None,
) -> None:
    """Upsert directory entities up the tree to repo_root (deduped via seen set)."""
    current = dir_path
    while current != repo_root and current != current.parent:
        did = _dir_id(current, repo_root)
        if did in seen:
            break
        seen.add(did)
        rel = str(current.relative_to(repo_root))
        parent_rel = (
            str(current.parent.relative_to(repo_root)) if current.parent != repo_root else "."
        )
        await store.upsert_entity(
            "directory",
            did,
            {
                "repository_id": repository_id,
                "branch": branch,
                "commit_hash": commit_hash,
                "content_hash": "",
                "path": rel,
                "parent_path": parent_rel,
            },
            tenant_id=tenant_id,
        )
        current = current.parent
