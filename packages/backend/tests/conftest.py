"""Pytest configuration and shared fixtures for the CodeAnalyzer test suite.

All fixtures that need live external services are marked with the
``@pytest.mark.integration`` marker and skipped in the default run.
Only unit tests (no network, no Docker) run in CI by default.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

# ── Environment overrides for tests (no real services needed) ─────────────────
os.environ.setdefault("RUNTIME_MODE", "local")
os.environ.setdefault("SQLITE_PATH", "/tmp/codeanalyzer_test.db")
os.environ.setdefault("SECRET_KEY", "test-secret-key-that-is-long-enough-32c")
os.environ.setdefault("NEO4J_URI", "bolt://localhost:7687")
os.environ.setdefault("QDRANT_HOST", "localhost")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("OLLAMA_BASE_URL", "http://localhost:11434")
os.environ["TESTING"] = "1"  # disables TrustedHostMiddleware so httpx test client works

if os.name == "nt":
    _TEST_TMP = Path(os.environ.get("CODEANALYZER_TEST_TMP", "C:/tmp/DatabaseAnalyzer_pytest"))
else:
    _TEST_TMP = Path(os.environ.get("CODEANALYZER_TEST_TMP", "/tmp/codeanalyzer_pytest"))
_TEST_TMP.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(_TEST_TMP)
os.environ["TMP"] = str(_TEST_TMP)
os.environ["TEMP"] = str(_TEST_TMP)

# ── Markers ───────────────────────────────────────────────────────────────────


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "integration: marks tests that require live Docker services (skipped by default)",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if not config.getoption("--run-integration", default=False):
        skip_integration = pytest.mark.skip(reason="Pass --run-integration to run")
        for item in items:
            if item.get_closest_marker("integration"):
                item.add_marker(skip_integration)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--run-integration",
        action="store_true",
        default=False,
        help="Run integration tests that require live services",
    )


# ── App fixture ───────────────────────────────────────────────────────────────


@pytest.fixture()
def app() -> FastAPI:
    """Return the FastAPI application instance."""
    # Import here so env overrides above are applied first
    from codeanalyzer.config import get_settings

    get_settings.cache_clear()  # type: ignore[attr-defined]

    # The rate limiter (Phase 10) is a process-wide singleton keyed by client
    # address; without resetting it, hundreds of tests sharing the same test
    # client "address" would eventually trip the default rate limit and start
    # failing unrelated tests partway through the suite.
    from codeanalyzer.middleware.rate_limit import reset_limiter

    reset_limiter()

    from codeanalyzer.main import create_app

    return create_app()


@pytest_asyncio.fixture()
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """Async HTTP client wired directly to the FastAPI app (no network)."""
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as ac:
        yield ac


# ── Health provider mock ──────────────────────────────────────────────────────


@pytest.fixture()
def mock_health_report() -> dict[str, Any]:
    """A fully-healthy HealthReport payload."""
    return {
        "status": "ok",
        "mode": "local",
        "version": "0.1.0",
        "services": [
            {"name": "postgres", "status": "ok", "latency_ms": 1.2, "detail": ""},
            {"name": "neo4j", "status": "ok", "latency_ms": 2.1, "detail": ""},
            {"name": "qdrant", "status": "ok", "latency_ms": 0.9, "detail": ""},
            {"name": "redis", "status": "ok", "latency_ms": 0.5, "detail": ""},
            {"name": "ollama", "status": "ok", "latency_ms": 3.4, "detail": ""},
        ],
    }
