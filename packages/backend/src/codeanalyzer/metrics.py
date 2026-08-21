"""Prometheus metrics — request counts and latency histograms.

Exposed unauthenticated at /metrics (like /health) since Prometheus scrapers
don't carry app tokens; only counts/latencies/labels are exposed, never
request bodies, query strings, or any source-code content.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Histogram,
    generate_latest,
)

REQUEST_COUNT = Counter(
    "codeanalyzer_http_requests_total",
    "Total HTTP requests",
    ["method", "path", "status_code"],
)

REQUEST_LATENCY = Histogram(
    "codeanalyzer_http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "path"],
)

RequestResponseHandler = Callable[[Request], Awaitable[Response]]


def _route_template(request: Request) -> str:
    """Prefer the matched route's path template over the raw URL path so
    e.g. /api/v1/jobs/abc123 and /api/v1/jobs/def456 collapse into one
    label (/api/v1/jobs/{job_id}) instead of creating unbounded label
    cardinality — one series per distinct ID would eventually exhaust
    Prometheus memory on a busy server.
    """
    route = request.scope.get("route")
    if route is not None and hasattr(route, "path"):
        return str(route.path)
    return request.url.path


async def metrics_middleware(request: Request, call_next: RequestResponseHandler) -> Response:
    start = time.monotonic()
    response = await call_next(request)
    duration = time.monotonic() - start

    path = _route_template(request)
    REQUEST_COUNT.labels(method=request.method, path=path, status_code=response.status_code).inc()
    REQUEST_LATENCY.labels(method=request.method, path=path).observe(duration)

    return response


def metrics_endpoint() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
