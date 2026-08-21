"""Tests for Phase 10 hardening: rate limiting, request size/timeout limits,
and Prometheus metrics.
"""

from __future__ import annotations

import asyncio

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
class TestMetricsEndpoint:
    async def test_metrics_returns_200(self, client: AsyncClient) -> None:
        resp = await client.get("/metrics")
        assert resp.status_code == 200

    async def test_metrics_is_prometheus_format(self, client: AsyncClient) -> None:
        resp = await client.get("/metrics")
        assert "text/plain" in resp.headers["content-type"]
        assert "codeanalyzer_http_requests_total" in resp.text

    async def test_metrics_records_request_count(self, client: AsyncClient) -> None:
        await client.get("/health")
        resp = await client.get("/metrics")
        assert 'codeanalyzer_http_requests_total{method="GET"' in resp.text

    async def test_metrics_does_not_require_auth(self, client: AsyncClient) -> None:
        # /metrics must behave like /health — never gated even in cloud mode.
        # (RUNTIME_MODE=local by default in tests; see test_auth.py for the
        # cloud-mode equivalent verification of /health.)
        resp = await client.get("/metrics")
        assert resp.status_code == 200


@pytest.mark.asyncio
class TestRequestBodySizeLimit:
    async def test_oversized_body_rejected(self, client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
        # Simulate a client claiming a huge body via Content-Length without
        # actually sending gigabytes of bytes over the wire.
        resp = await client.post(
            "/api/v1/repositories/scan",
            content=b'{"path": "/workspace"}',
            headers={"Content-Length": str(50 * 1024 * 1024)},  # 50 MiB > 10 MiB limit
        )
        assert resp.status_code == 413

    async def test_normal_sized_body_accepted(self, client: AsyncClient) -> None:
        resp = await client.post(
            "/api/v1/repositories/scan",
            json={"path": "/definitely/does/not/exist"},
        )
        # Passes the size gate; fails later for an unrelated reason (bad path) — 400, not 413.
        assert resp.status_code == 400


@pytest.mark.asyncio
class TestRequestTimeout:
    async def test_slow_handler_times_out(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from httpx import ASGITransport

        monkeypatch.setenv("REQUEST_TIMEOUT_SECONDS", "0.05")
        from codeanalyzer.config import get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.middleware.rate_limit import reset_limiter

        reset_limiter()
        from codeanalyzer.main import create_app

        app = create_app()

        @app.get("/__slow_test_route")
        async def slow_route() -> dict:
            await asyncio.sleep(1.0)
            return {"ok": True}

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            resp = await ac.get("/__slow_test_route")
        assert resp.status_code == 504
        get_settings.cache_clear()  # type: ignore[attr-defined]

    async def test_chat_route_exempt_from_timeout(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """SSE routes (path ending in /chat or /events) must not be killed by
        the request timeout — they're long-lived by design.
        """
        from httpx import ASGITransport

        monkeypatch.setenv("REQUEST_TIMEOUT_SECONDS", "0.05")
        from codeanalyzer.config import get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.middleware.rate_limit import reset_limiter

        reset_limiter()
        from codeanalyzer.main import create_app

        app = create_app()

        @app.get("/__slow_test_route/chat")
        async def slow_chat_route() -> dict:
            await asyncio.sleep(0.2)
            return {"ok": True}

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            resp = await ac.get("/__slow_test_route/chat")
        assert resp.status_code == 200
        get_settings.cache_clear()  # type: ignore[attr-defined]


@pytest.mark.asyncio
class TestRateLimiting:
    async def test_auth_login_rate_limited_after_threshold(self) -> None:
        """`@limiter.limit(...)` in api/auth.py reads settings.rate_limit_auth
        at *module import time* (correct for production — env vars are fixed
        for the life of the process, set once at container startup), so this
        test exercises the real default ("10/minute") rather than trying to
        monkeypatch a value the decorator already captured.
        """
        from httpx import ASGITransport

        from codeanalyzer.config import get_settings
        from codeanalyzer.main import create_app
        from codeanalyzer.middleware.rate_limit import reset_limiter

        reset_limiter()  # start this test with a clean counter
        app = create_app()
        limit = int(get_settings().rate_limit_auth.split("/")[0])

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            statuses = []
            for _ in range(limit + 2):
                resp = await ac.post(
                    "/auth/login",
                    json={"tenant_name": "x", "username": "y", "password": "z"},
                )
                statuses.append(resp.status_code)

        assert 429 in statuses, f"Expected a 429 among {statuses} after exceeding {limit}/minute"
        reset_limiter()

    async def test_default_limit_does_not_trip_on_a_handful_of_requests(
        self, client: AsyncClient
    ) -> None:
        """Sanity check the *other* direction: normal test traffic (a few
        requests) must never be rate-limited by the global default.
        """
        for _ in range(5):
            resp = await client.get("/api/v1/status")
            assert resp.status_code != 429
