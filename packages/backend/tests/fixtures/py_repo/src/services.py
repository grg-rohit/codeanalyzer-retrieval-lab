"""Service layer for the fixture Python repo."""
from __future__ import annotations

from tests.fixtures.py_repo.src.models import Post, User
from tests.fixtures.py_repo.src.repository import PostRepository, UserRepository

from codeanalyzer.parsers.base import ParsedEntity  # noqa: F401 — intentional import for fixture


class UserService:
    def __init__(self, repo: UserRepository) -> None:
        self._repo = repo

    def get_user(self, user_id: int) -> User | None:
        return self._repo.find_by_id(user_id)

    def create_user(self, name: str, email: str) -> User:
        user = User(id=0, name=name, email=email)
        return self._repo.save(user)

    def delete_user(self, user_id: int) -> bool:
        user = self.get_user(user_id)
        if user is None:
            return False
        self._repo.delete(user_id)
        return True


class PostService:
    def __init__(self, post_repo: PostRepository, user_repo: UserRepository) -> None:
        self._posts = post_repo
        self._users = user_repo

    def create_post(self, title: str, body: str, author_id: int) -> Post:
        author = self._users.find_by_id(author_id)
        if author is None:
            raise ValueError(f"Author {author_id} not found")
        post = Post(id=0, title=title, body=body, author_id=author_id)
        return self._posts.save(post)

    def list_posts(self, limit: int = 20) -> list[Post]:
        return self._posts.list_all(limit=limit)
