"""Data models for the fixture Python repo."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class User:
    id: int
    name: str
    email: str
    roles: list[str] = field(default_factory=list)

    def is_admin(self) -> bool:
        return "admin" in self.roles

    def full_label(self) -> str:
        return f"{self.name} <{self.email}>"


@dataclass
class Post:
    id: int
    title: str
    body: str
    author_id: int
    tags: list[str] = field(default_factory=list)

    def word_count(self) -> int:
        return len(self.body.split())

    def summary(self, max_words: int = 20) -> str:
        words = self.body.split()
        return " ".join(words[:max_words])


@dataclass
class Comment:
    id: int
    post_id: int
    author_id: int
    text: str

    def is_empty(self) -> bool:
        return not self.text.strip()
