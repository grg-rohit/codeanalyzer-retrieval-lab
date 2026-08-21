"""Parse service — scan a repository directory, parse every supported file,
and persist entities + relationships to the MetadataStore.

The service is intentionally stateless: call parse_repository() any number
of times; unchanged files are skipped via content-hash just like the scanner.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import structlog

from codeanalyzer.parsers.dispatcher import parse_file
from codeanalyzer.providers.metadata_store import MetadataStore
from codeanalyzer.scanner.secrets import is_secret_file, is_secret_filename

logger = structlog.get_logger(__name__)

_PARSEABLE_EXTENSIONS: frozenset[str] = frozenset({
    ".py", ".pyi",
    ".ts", ".tsx",
    ".js", ".jsx", ".mjs",
    ".java", ".go", ".rb", ".rs",
    ".cs", ".php", ".swift", ".kt",
    ".html", ".css", ".scss",
    ".json", ".yaml", ".yml", ".toml",
    ".md", ".sql", ".sh",
})

_SKIP_DIRS: frozenset[str] = frozenset({
    ".git", "__pycache__", ".venv", "venv", "node_modules",
    ".next", "dist", "build", ".mypy_cache", ".ruff_cache",
    ".pytest_cache", "htmlcov",
})


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _entity_id(repo_id: str, file_path: str, entity_type: str, name: str) -> str:
    key = f"{repo_id}::{file_path}::{entity_type}::{name}"
    return f"{entity_type[:4]}-" + _sha256(key.encode())[:24]


def _rel_id(repo_id: str, source: str, target: str, rel_type: str) -> str:
    key = f"{repo_id}::{source}::{target}::{rel_type}"
    return "rel-" + _sha256(key.encode())[:24]


def _repo_id(repo_path: Path) -> str:
    return "repo-" + _sha256(str(repo_path.resolve()).encode())[:16]


@dataclass
class ParseStats:
    repository_id: str = ""
    files_parsed: int = 0
    files_skipped_unchanged: int = 0
    files_skipped_secret: int = 0
    files_skipped_unsupported: int = 0
    entities_upserted: int = 0
    relationships_upserted: int = 0
    errors: int = 0
    error_details: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if k != "error_details"}


async def parse_repository(
    repo_path: Path,
    store: MetadataStore,
    *,
    branch: str = "main",
    commit_hash: str = "",
    tenant_id: str | None = None,
) -> ParseStats:
    """Parse every supported source file under *repo_path* and persist results.

    Uses content-hash from the file store to skip unchanged files.
    Secret files are never parsed or stored.
    """
    repo_path = repo_path.resolve()
    if not repo_path.is_dir():
        raise ValueError(f"Not a directory: {repo_path}")

    await store.initialize()
    repository_id = _repo_id(repo_path)
    stats = ParseStats(repository_id=repository_id)

    for file_path in _walk(repo_path):
        # Secret filename → skip entirely
        if is_secret_filename(file_path):
            stats.files_skipped_secret += 1
            continue

        # Unsupported extension → skip
        if file_path.suffix.lower() not in _PARSEABLE_EXTENSIONS:
            stats.files_skipped_unsupported += 1
            continue

        # Read content
        try:
            raw = file_path.read_bytes()
        except OSError as exc:
            stats.errors += 1
            stats.error_details.append(f"{file_path}: {exc}")
            continue

        content_hash = _sha256(raw)
        rel_str = str(file_path.relative_to(repo_path))
        file_id = "file-" + _sha256(f"{repository_id}::{rel_str}".encode())[:24]

        # Incremental skip — parse-hash stored in the file entity's content_hash
        stored_hash = await store.get_content_hash("file", file_id, tenant_id=tenant_id)
        if stored_hash == content_hash:
            stats.files_skipped_unchanged += 1
            continue

        # Content-level secret check
        text = raw.decode("utf-8", errors="replace")
        is_sec, _ = is_secret_file(file_path, content=text)
        if is_sec:
            stats.files_skipped_secret += 1
            continue

        # Parse
        try:
            result = parse_file(file_path, text)
        except Exception as exc:
            stats.errors += 1
            stats.error_details.append(f"parse error {file_path}: {exc}")
            continue

        if result.has_errors():
            for err in result.errors:
                stats.error_details.append(f"{file_path}: {err}")

        # Persist entities — skip pure-metadata types that have no DB table
        _SKIP_ENTITY_TYPES = {"import", "file"}
        for ent in result.entities:
            if ent.entity_type in _SKIP_ENTITY_TYPES:
                continue
            ent_id = _entity_id(repository_id, rel_str, ent.entity_type, ent.name)
            loc = ent.source_location
            await store.upsert_entity(
                ent.entity_type,
                ent_id,
                {
                    "repository_id": repository_id,
                    "branch": branch,
                    "commit_hash": commit_hash,
                    "content_hash": content_hash,
                    "source_file": rel_str,
                    "start_line": loc.start_line if loc else None,
                    "end_line": loc.end_line if loc else None,
                    "start_col": loc.start_col if loc else None,
                    "end_col": loc.end_col if loc else None,
                    "confidence": ent.confidence,
                    "extra": json.dumps(ent.extra) if ent.extra else None,
                    # Entity-type-specific columns filled via extra where possible
                    "name": ent.name,
                    "qualified_name": ent.qualified_name,
                },
                tenant_id=tenant_id,
            )
            stats.entities_upserted += 1

        # Persist relationships
        for rel in result.relationships:
            rel_id = _rel_id(repository_id, rel.source_entity, rel.target_entity, rel.relationship_type)
            await store.upsert_relationship(
                rel_id=rel_id,
                repository_id=repository_id,
                source_entity=rel.source_entity,
                target_entity=rel.target_entity,
                relationship_type=rel.relationship_type,
                branch=branch,
                commit_hash=commit_hash,
                source_file=rel_str,
                confidence=rel.confidence,
                extra=json.dumps(rel.extra) if rel.extra else None,
                tenant_id=tenant_id,
            )
            stats.relationships_upserted += 1

        stats.files_parsed += 1

        # Store a sentinel file record so the next parse can skip unchanged files
        await store.upsert_entity("file", file_id, {
            "repository_id": repository_id,
            "branch": branch,
            "commit_hash": commit_hash,
            "content_hash": content_hash,
            "path": rel_str,
            "language": file_path.suffix.lower().lstrip(".") or None,
            "size_bytes": len(raw),
            "is_binary": 0,
            "is_secret": 0,
        }, tenant_id=tenant_id)

    logger.info(
        "parse complete",
        repository_id=repository_id,
        files_parsed=stats.files_parsed,
        entities=stats.entities_upserted,
        relationships=stats.relationships_upserted,
        skipped_unchanged=stats.files_skipped_unchanged,
        errors=stats.errors,
    )
    return stats


def _walk(root: Path) -> list[Path]:
    files: list[Path] = []
    for item in sorted(root.rglob("*")):
        if not item.is_file():
            continue
        parts = item.relative_to(root).parts
        if any(p in _SKIP_DIRS for p in parts[:-1]):
            continue
        files.append(item)
    return files
