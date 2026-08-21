"""Serializers for the fixture Python repo."""
from __future__ import annotations

import json
from typing import Any

from tests.fixtures.py_repo.src.models import Comment, Post, User


def serialize_user(user: User) -> dict[str, Any]:
    return {"id": user.id, "name": user.name, "email": user.email, "roles": user.roles}


def serialize_post(post: Post) -> dict[str, Any]:
    return {
        "id": post.id,
        "title": post.title,
        "body": post.body,
        "author_id": post.author_id,
        "tags": post.tags,
        "word_count": post.word_count(),
    }


def serialize_comment(comment: Comment) -> dict[str, Any]:
    return {
        "id": comment.id,
        "post_id": comment.post_id,
        "author_id": comment.author_id,
        "text": comment.text,
    }


def to_json(obj: Any) -> str:
    return json.dumps(obj, default=str, indent=2)


def from_json(raw: str) -> Any:
    return json.loads(raw)
