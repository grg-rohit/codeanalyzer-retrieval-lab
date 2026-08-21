"""FastAPI application factory.

Exports a single ``app`` instance that is imported by uvicorn and tests.

Routers registered here:
  /health        — liveness + dependency health (Phase 0)
  /api/v1        — versioned REST API (feature routers added each phase)

Middleware:
  - CORS (restricted to localhost by default)
  - Structured JSON request logging (no source-code content)
  - Trusted-host enforcement
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from codeanalyzer import __version__
from codeanalyzer.api.auth import router as auth_router
from codeanalyzer.api.v1.router import router as v1_router
from codeanalyzer.config import get_settings
from codeanalyzer.health import DefaultHealthProvider
from codeanalyzer.logging_config import configure_logging
from codeanalyzer.metrics import metrics_endpoint, metrics_middleware
from codeanalyzer.middleware.rate_limit import get_limiter
from codeanalyzer.middleware.request_limits import (
    make_body_size_limit_middleware,
    make_timeout_middleware,
)

# Configure structured logging as early as possible
_settings = get_settings()
configure_logging(_settings.log_level)

logger = structlog.get_logger(__name__)


# ── Lifespan ──────────────────────────────────────────────────────────────────


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Run startup / shutdown logic."""
    settings = get_settings()
    logger.info("codeanalyzer starting", version=__version__, mode=settings.runtime_mode.value)
    yield
    logger.info("codeanalyzer shutting down")


# ── Application factory ───────────────────────────────────────────────────────


def create_app() -> FastAPI:
    settings = get_settings()

    application = FastAPI(
        title="CodeAnalyzer",
        description="Offline-first hybrid code intelligence platform",
        version=__version__,
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )

    # ── Middleware (order matters — registered last runs first) ───────────────

    # Trusted hosts — only enforce in production; dev and test allow any host
    import os as _os

    _testing = _os.environ.get("TESTING", "0") == "1"
    if not settings.api_reload and not _testing:
        allowed_hosts = ["localhost", "127.0.0.1", "api", "*.codeanalyzer.internal"]
        application.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)

    # CORS — restricted; frontend origin is the only allowed external origin
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Accept"],
    )

    # Rate limiting — every route, in-process memory store (see rate_limit.py)
    limiter = get_limiter()
    application.state.limiter = limiter
    # slowapi's handler is typed narrower (RateLimitExceeded) than Starlette's
    # generic Exception handler signature — a stub-typing mismatch, not a
    # real incompatibility (this is the documented slowapi+FastAPI wiring).
    application.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]
    application.add_middleware(SlowAPIMiddleware)

    # Request body size cap — reject oversized bodies (413) before they're read
    application.middleware("http")(
        make_body_size_limit_middleware(settings.max_request_body_bytes)
    )

    # Request timeout — long-hanging handlers get a 504 instead of tying up a
    # worker forever; SSE routes (chat/job-events) are exempt, see the module.
    application.middleware("http")(
        make_timeout_middleware(settings.request_timeout_seconds)
    )

    # Prometheus metrics — request count + latency histograms
    application.middleware("http")(metrics_middleware)

    # Request timing + structured logging
    @application.middleware("http")
    async def log_requests(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        start = time.monotonic()
        response = await call_next(request)
        duration_ms = round((time.monotonic() - start) * 1000, 1)
        logger.info(
            "http_request",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_ms=duration_ms,
            # Never log query strings — they may contain tokens
        )
        return response

    # ── Routers ───────────────────────────────────────────────────────────────

    @application.get("/health", tags=["meta"], summary="Platform health check")
    async def health() -> JSONResponse:
        """Return the health status of all platform services.

        Always returns HTTP 200; the ``status`` field in the body reflects
        the actual health (ok | degraded | unavailable).
        """
        provider = DefaultHealthProvider()
        report = await provider.check()
        return JSONResponse(content=report.to_dict())

    @application.get("/metrics", tags=["meta"], summary="Prometheus metrics", include_in_schema=False)
    async def metrics() -> Response:
        """Prometheus-format request count and latency metrics.

        Unprotected, like /health — Prometheus scrapers don't carry app
        tokens. Only counts/latencies/labels are exposed, never request
        bodies or source-code content.
        """
        return metrics_endpoint()

    # /auth — unprotected (issues the tokens the rest of the API requires)
    application.include_router(auth_router)

    application.include_router(v1_router, prefix="/api/v1")

    # ── Exception handlers ────────────────────────────────────────────────────

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.error("unhandled_exception", exc_type=type(exc).__name__, path=request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"},
        )

    return application


app = create_app()
