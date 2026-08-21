"""Sample models module for scanner fixture tests."""

from dataclasses import dataclass


@dataclass
class User:
    id: int
    name: str
    email: str


@dataclass
class Post:
    id: int
    title: str
    body: str
    author_id: int


def get_user(user_id: int) -> User:
    """Fetch a user by ID."""
    raise NotImplementedError


def create_post(title: str, body: str, author_id: int) -> Post:
    """Create a new post."""
    raise NotImplementedError
