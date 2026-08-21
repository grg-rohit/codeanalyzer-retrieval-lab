"""Middleware classes for the fixture Python repo."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any


class RateLimiter:
    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._counts: dict[str, int] = {}

    def is_allowed(self, client_id: str) -> bool:
        count = self._counts.get(client_id, 0)
        if count >= self.max_requests:
            return False
        self._counts[client_id] = count + 1
        return True

    def reset(self, client_id: str) -> None:
        self._counts.pop(client_id, None)


class RequestLogger:
    def __init__(self, log_fn: Callable[[str], None] | None = None) -> None:
        self._log = log_fn or print

    def log_request(self, method: str, path: str, status: int) -> None:
        self._log(f"{method} {path} -> {status}")


class AuthMiddleware:
    def __init__(self, secret: str) -> None:
        self._secret = secret

    def authenticate(self, token: str) -> bool:
        return token == self._secret

    def require_auth(self, handler: Callable[..., Any]) -> Callable[..., Any]:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            return handler(*args, **kwargs)
        return wrapper
