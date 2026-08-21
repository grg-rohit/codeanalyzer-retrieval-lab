"""Repository pattern for the fixture Python repo."""
from __future__ import annotations

from abc import ABC, abstractmethod

from tests.fixtures.py_repo.src.models import Post, User


class BaseRepository(ABC):
    @abstractmethod
    def find_by_id(self, entity_id: int) -> object | None: ...
    @abstractmethod
    def save(self, entity: object) -> object: ...
    @abstractmethod
    def delete(self, entity_id: int) -> None: ...


class UserRepository(BaseRepository):
    def __init__(self) -> None:
        self._store: dict[int, User] = {}
        self._next_id = 1

    def find_by_id(self, entity_id: int) -> User | None:
        return self._store.get(entity_id)

    def save(self, entity: User) -> User:
        if entity.id == 0:
            entity = User(
                id=self._next_id,
                name=entity.name,
                email=entity.email,
                roles=entity.roles,
            )
            self._next_id += 1
        self._store[entity.id] = entity
        return entity

    def delete(self, entity_id: int) -> None:
        self._store.pop(entity_id, None)

    def list_all(self, limit: int = 100) -> list[User]:
        return list(self._store.values())[:limit]


class PostRepository(BaseRepository):
    def __init__(self) -> None:
        self._store: dict[int, Post] = {}
        self._next_id = 1

    def find_by_id(self, entity_id: int) -> Post | None:
        return self._store.get(entity_id)

    def save(self, entity: Post) -> Post:
        if entity.id == 0:
            entity = Post(
                id=self._next_id,
                title=entity.title,
                body=entity.body,
                author_id=entity.author_id,
                tags=entity.tags,
            )
            self._next_id += 1
        self._store[entity.id] = entity
        return entity

    def delete(self, entity_id: int) -> None:
        self._store.pop(entity_id, None)

    def list_all(self, limit: int = 100) -> list[Post]:
        return list(self._store.values())[:limit]
