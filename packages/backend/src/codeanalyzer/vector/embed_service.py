"""Embed service — scan + parse + embed pipeline.

For every supported source file in a repository:
  1. Read file bytes, compute SHA-256
  2. Skip if content hash unchanged (idempotent)
  3. Reject secret files (never embedded)
  4. Retrieve entity metadata for the file from the metadata store
  5. Chunk the file content using entity boundaries
  6. Embed each chunk via the EmbeddingProvider
  7. Upsert vectors into QdrantVectorStore (collection = repository_id)

No source-code text is ever stored in Qdrant payloads — only metadata.
No secret values are passed to the embedding provider.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import structlog

from codeanalyzer.providers.embedding import EmbeddingProvider
from codeanalyzer.providers.metadata_store import MetadataStore
from codeanalyzer.providers.vector_store import VectorPoint, VectorStore
from codeanalyzer.scanner.secrets import is_secret_file, is_secret_filename
from codeanalyzer.vector.chunker import Chunk, chunk_entities

logger = structlog.get_logger(__name__)

_EMBED_EXTENSIONS: frozenset[str] = frozenset({
    ".py", ".pyi", ".ts", ".tsx", ".js", ".jsx",
    ".java", ".go", ".rb", ".rs", ".cs", ".php",
    ".md", ".txt", ".yaml", ".yml", ".json", ".toml",
})

_SKIP_DIRS: frozenset[str] = frozenset({
    ".git", "__pycache__", ".venv", "venv", "node_modules",
    ".next", "dist", "build", ".mypy_cache",
})

# Key used to store the embed-hash so we can skip unchanged files
_EMBED_HASH_PREFIX = "embed-hash::"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _repo_id(repo_path: Path) -> str:
    return "repo-" + _sha256(str(repo_path.resolve()).encode())[:16]


def _collection_name(repository_id: str) -> str:
    """Qdrant collection name: alphanum + underscore only, max 64 chars."""
    safe = repository_id.replace("-", "_")[:64]
    return f"ca_{safe}"


@dataclass
class EmbedStats:
    repository_id: str = ""
    collection: str = ""
    files_embedded: int = 0
    files_skipped_unchanged: int = 0
    files_skipped_secret: int = 0
    files_skipped_unsupported: int = 0
    chunks_total: int = 0
    vectors_upserted: int = 0
    errors: int = 0
    error_details: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if k != "error_details"}


async def embed_repository(
    repo_path: Path,
    meta_store: MetadataStore,
    vector_store: VectorStore,
    embedder: EmbeddingProvider,
    *,
    branch: str = "main",
    batch_size: int = 32,
) -> EmbedStats:
    """Embed every supported source file under *repo_path*.

    Uses content-hash to skip unchanged files (idempotent).
    Secret files and files whose names match secret patterns are never embedded.
    """
    repo_path = repo_path.resolve()
    if not repo_path.is_dir():
        raise ValueError(f"Not a directory: {repo_path}")

    await meta_store.initialize()
    repository_id = _repo_id(repo_path)
    collection = _collection_name(repository_id)
    stats = EmbedStats(repository_id=repository_id, collection=collection)

    # Ensure Qdrant collection exists
    await vector_store.ensure_collection(collection, embedder.dimension)

    for file_path in _walk(repo_path):
        # 1. Secret filename → skip
        if is_secret_filename(file_path):
            stats.files_skipped_secret += 1
            continue

        # 2. Unsupported extension → skip
        if file_path.suffix.lower() not in _EMBED_EXTENSIONS:
            stats.files_skipped_unsupported += 1
            continue

        # 3. Read bytes
        try:
            raw = file_path.read_bytes()
        except OSError as exc:
            stats.errors += 1
            stats.error_details.append(f"{file_path}: {exc}")
            continue

        content_hash = _sha256(raw)
        rel_str = str(file_path.relative_to(repo_path))

        # 4. Incremental skip — compare embed hash stored in metadata
        stored_hash = await meta_store.get_content_hash("file", _file_id(repository_id, rel_str))
        if stored_hash == content_hash:
            stats.files_skipped_unchanged += 1
            continue

        # 5. Content secret check
        text = raw.decode("utf-8", errors="replace")
        is_sec, _ = is_secret_file(file_path, content=text)
        if is_sec:
            stats.files_skipped_secret += 1
            continue

        # 6. Retrieve entity metadata for this file
        file_entities = await _get_file_entities(meta_store, repository_id, rel_str)

        # 7. Chunk
        chunks = chunk_entities(rel_str, text, file_entities, repository_id)
        if not chunks:
            stats.files_skipped_unsupported += 1
            continue

        stats.chunks_total += len(chunks)

        # 8. Embed in batches, upsert to Qdrant
        try:
            await _embed_and_upsert(
                chunks, embedder, vector_store, collection, batch_size, stats
            )
            stats.files_embedded += 1
            # Write sentinel so next run detects this file as unchanged
            await meta_store.upsert_entity("file", _file_id(repository_id, rel_str), {
                "repository_id": repository_id,
                "branch": branch,
                "commit_hash": "",
                "content_hash": content_hash,
                "path": rel_str,
                "language": file_path.suffix.lower().lstrip(".") or None,
                "size_bytes": len(raw),
                "is_binary": 0,
                "is_secret": 0,
            })
        except Exception as exc:
            stats.errors += 1
            stats.error_details.append(f"embed {rel_str}: {exc}")

    logger.info(
        "embed complete",
        repository_id=repository_id,
        collection=collection,
        files=stats.files_embedded,
        vectors=stats.vectors_upserted,
        errors=stats.errors,
    )
    return stats


async def _embed_and_upsert(
    chunks: list[Chunk],
    embedder: EmbeddingProvider,
    vector_store: VectorStore,
    collection: str,
    batch_size: int,
    stats: EmbedStats,
) -> None:
    for i in range(0, len(chunks), batch_size):
        batch = chunks[i: i + batch_size]
        texts = [c.text for c in batch]
        vectors = await embedder.embed_batch(texts)

        points = [
            VectorPoint(
                id=chunk.chunk_id,
                vector=vec,
                payload={
                    "entity_id": chunk.entity_id,
                    "entity_type": chunk.entity_type,
                    "file_path": chunk.file_path,
                    "start_line": chunk.start_line,
                    "end_line": chunk.end_line,
                    "repository_id": chunk.repository_id,
                    # text is intentionally NOT stored in the payload
                },
            )
            for chunk, vec in zip(batch, vectors, strict=False)
        ]
        await vector_store.upsert(collection, points)
        stats.vectors_upserted += len(points)


async def _get_file_entities(
    store: MetadataStore,
    repository_id: str,
    file_path: str,
) -> list[dict[str, Any]]:
    """Return all structural entities for a given file."""
    entity_types = ("function", "method", "class", "component", "hook")
    entities: list[dict[str, Any]] = []
    for et in entity_types:
        try:
            rows = await store.list_entities(
                et,
                filters={"repository_id": repository_id, "source_file": file_path},
                limit=500,
            )
            for r in rows:
                r["entity_type"] = et
            entities.extend(rows)
        except ValueError:
            pass
    return entities


def _file_id(repository_id: str, rel_str: str) -> str:
    key = f"{repository_id}::{rel_str}"
    return "file-" + _sha256(key.encode())[:24]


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
