"""Route handler stubs for the fixture Python repo."""
from __future__ import annotations

from typing import Any


def get_users() -> list[dict[str, Any]]:
    return []


def get_user(user_id: int) -> dict[str, Any]:
    return {"id": user_id, "name": "stub"}


def create_user(body: dict[str, Any]) -> dict[str, Any]:
    return {**body, "id": 1}


def update_user(user_id: int, body: dict[str, Any]) -> dict[str, Any]:
    return {**body, "id": user_id}


def delete_user(user_id: int) -> dict[str, bool]:
    return {"deleted": True}


def get_posts() -> list[dict[str, Any]]:
    return []


def get_post(post_id: int) -> dict[str, Any]:
    return {"id": post_id, "title": "stub"}


def create_post(body: dict[str, Any]) -> dict[str, Any]:
    return {**body, "id": 1}
