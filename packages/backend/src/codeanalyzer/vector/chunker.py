"""Code chunker — splits source files into embeddable text chunks.

Strategy:
- Function / method bodies ≤ 512 tokens each → one chunk per function
- Files that have no parseable functions → split at blank-line boundaries
  into chunks of at most MAX_LINES lines
- Chunks contain no secret values (caller must pre-screen with secret scanner)
- Source location metadata (file_path, start_line, end_line) attached to every chunk

A "token" here is approximated as 4 characters (GPT convention) to avoid
importing a heavy tokeniser at runtime.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

MAX_TOKENS = 512
CHARS_PER_TOKEN = 4
MAX_CHARS = MAX_TOKENS * CHARS_PER_TOKEN   # 2048 chars
MAX_LINES = 60                             # fallback split for plain files


@dataclass
class Chunk:
    """A single embeddable text chunk."""

    text: str
    chunk_id: str                   # deterministic: sha256(repo_id + file_path + start_line)
    file_path: str
    start_line: int
    end_line: int
    repository_id: str
    entity_id: str = ""             # set when chunk comes from a known entity
    entity_type: str = "file"
    extra: dict[str, Any] = field(default_factory=dict)

    def token_estimate(self) -> int:
        return max(1, len(self.text) // CHARS_PER_TOKEN)


def _chunk_id(repository_id: str, file_path: str, start_line: int) -> str:
    import hashlib

    key = f"{repository_id}::{file_path}::{start_line}"
    return "chk-" + hashlib.sha256(key.encode()).hexdigest()[:24]


def chunk_text(
    text: str,
    file_path: str,
    repository_id: str,
    *,
    entity_id: str = "",
    entity_type: str = "file",
    base_line: int = 1,
) -> list[Chunk]:
    """Split *text* into MAX_TOKENS-sized chunks.

    If the text fits in a single chunk it is returned as-is.
    Long texts are split on blank lines first, then on hard character limits.
    """
    if not text.strip():
        return []

    lines = text.splitlines(keepends=True)
    chunks: list[Chunk] = []

    current_lines: list[str] = []
    current_start = base_line

    for i, line in enumerate(lines):
        current_lines.append(line)
        current_text = "".join(current_lines)

        is_last = i == len(lines) - 1
        at_blank = line.strip() == "" and len(current_lines) >= MAX_LINES // 2
        over_limit = len(current_text) >= MAX_CHARS

        if (at_blank or over_limit or is_last) and current_lines:
            chunk_text_val = "".join(current_lines).rstrip()
            if chunk_text_val:
                end_line = current_start + len(current_lines) - 1
                chunks.append(Chunk(
                    text=chunk_text_val,
                    chunk_id=_chunk_id(repository_id, file_path, current_start),
                    file_path=file_path,
                    start_line=current_start,
                    end_line=end_line,
                    repository_id=repository_id,
                    entity_id=entity_id,
                    entity_type=entity_type,
                ))
            current_start = base_line + i + 1
            current_lines = []

    # Handle any remaining lines
    if current_lines:
        remaining = "".join(current_lines).rstrip()
        if remaining:
            end_line = current_start + len(current_lines) - 1
            chunks.append(Chunk(
                text=remaining,
                chunk_id=_chunk_id(repository_id, file_path, current_start),
                file_path=file_path,
                start_line=current_start,
                end_line=end_line,
                repository_id=repository_id,
                entity_id=entity_id,
                entity_type=entity_type,
            ))

    return chunks


def chunk_entities(
    file_path: str,
    file_content: str,
    entities: list[dict[str, Any]],
    repository_id: str,
) -> list[Chunk]:
    """Generate one chunk per entity, falling back to whole-file chunks.

    Each entity chunk contains the lines from start_line to end_line.
    If no entities have line numbers, the whole file is chunked as plain text.
    """
    lines = file_content.splitlines(keepends=True)
    chunks: list[Chunk] = []

    located = [
        e for e in entities
        if e.get("start_line") and e.get("end_line")
        and e["entity_type"] in ("function", "method", "class", "component", "hook")
    ]

    if not located:
        return chunk_text(
            file_content, file_path, repository_id,
            entity_type="file",
        )

    for ent in located:
        sl = int(ent["start_line"]) - 1   # 0-indexed
        el = int(ent["end_line"])          # exclusive
        sl = max(0, sl)
        el = min(el, len(lines))
        body = "".join(lines[sl:el])
        if not body.strip():
            continue
        # Split body if it exceeds MAX_CHARS
        for sub in chunk_text(
            body, file_path, repository_id,
            entity_id=ent.get("id", ""),
            entity_type=ent.get("entity_type", "function"),
            base_line=sl + 1,
        ):
            chunks.append(sub)

    return chunks
