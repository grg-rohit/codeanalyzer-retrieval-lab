"""Request size limit and timeout middleware.

Two independent protections against a single slow/oversized client tying up
a worker: a `Content-Length`-based body size cap (returns 413 before the
body is even read) and a wall-clock timeout around the whole request/response
cycle (returns 504 if a handler hangs — e.g. an unreachable upstream LLM).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

import structlog
from fastapi import Request, Response
from starlette.responses import JSONResponse

logger = structlog.get_logger(__name__)

RequestResponseHandler = Callable[[Request], Awaitable[Response]]


def make_body_size_limit_middleware(max_bytes: int) -> Callable[[Request, RequestResponseHandler], Awaitable[Response]]:
    async def middleware(request: Request, call_next: RequestResponseHandler) -> Response:
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                length = int(content_length)
            except ValueError:
                length = 0
            if length > max_bytes:
                logger.warning(
                    "request_body_too_large",
                    path=request.url.path,
                    content_length=length,
                    max_bytes=max_bytes,
                )
                return JSONResponse(
                    status_code=413,
                    content={"detail": f"Request body exceeds {max_bytes} byte limit"},
                )
        return await call_next(request)

    return middleware


def make_timeout_middleware(
    timeout_seconds: float,
) -> Callable[[Request, RequestResponseHandler], Awaitable[Response]]:
    async def middleware(request: Request, call_next: RequestResponseHandler) -> Response:
        # Streaming responses (SSE chat/job-events) are long-lived by design —
        # the timeout wraps handler *setup*, not the full stream duration, so
        # exempt those paths rather than kill an intentionally open connection.
        if request.url.path.endswith(("/chat", "/events")):
            return await call_next(request)
        try:
            return await asyncio.wait_for(call_next(request), timeout=timeout_seconds)
        except TimeoutError:
            logger.warning("request_timeout", path=request.url.path, timeout_seconds=timeout_seconds)
            return JSONResponse(
                status_code=504,
                content={"detail": f"Request exceeded {timeout_seconds}s timeout"},
            )

    return middleware
