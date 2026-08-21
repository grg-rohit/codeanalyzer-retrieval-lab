"""Utility functions for the fixture Python repo."""
from __future__ import annotations

import hashlib
import re


def slugify(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    return re.sub(r"[\s_-]+", "-", text)


def sha256_hex(data: str) -> str:
    return hashlib.sha256(data.encode()).hexdigest()


def paginate(items: list[object], page: int, size: int = 20) -> list[object]:
    start = (page - 1) * size
    return items[start: start + size]


def truncate(text: str, max_len: int = 100, suffix: str = "...") -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - len(suffix)] + suffix


def flatten(nested: list[list[object]]) -> list[object]:
    return [item for sublist in nested for item in sublist]
