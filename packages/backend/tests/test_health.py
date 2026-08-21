"""Tests for the /health endpoint and DefaultHealthProvider.

All tests in this module are unit tests: external service calls are mocked
so no Docker stack is required.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient

from codeanalyzer.providers.runtime_health import (
    HealthReport,
    ServiceHealth,
    ServiceStatus,
)

# ── /health endpoint ──────────────────────────────────────────────────────────


class TestHealthEndpoint:
    """HTTP-level tests for GET /health."""

    @pytest.mark.asyncio
    async def test_health_returns_200(self, client: AsyncClient) -> None:
        """The /health endpoint always returns HTTP 200."""
        with patch(
            "codeanalyzer.health.DefaultHealthProvider.check",
            new_callable=AsyncMock,
        ) as mock_check:
            mock_check.return_value = HealthReport(
                status=ServiceStatus.OK,
                mode="local",
                version="0.1.0",
                services=[],
            )
            resp = await client.get("/health")

        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_health_body_contains_status(self, client: AsyncClient) -> None:
        """Response body contains 'status' and 'mode' fields."""
        with patch(
            "codeanalyzer.health.DefaultHealthProvider.check",
            new_callable=AsyncMock,
        ) as mock_check:
            mock_check.return_value = HealthReport(
                status=ServiceStatus.OK,
                mode="auto",
                version="0.1.0",
                services=[],
            )
            resp = await client.get("/health")

        body = resp.json()
        assert "status" in body
        assert "mode" in body
        assert body["status"] == "ok"

    @pytest.mark.asyncio
    async def test_health_degraded_still_200(self, client: AsyncClient) -> None:
        """A degraded health report still returns HTTP 200 (not 503)."""
        with patch(
            "codeanalyzer.health.DefaultHealthProvider.check",
            new_callable=AsyncMock,
        ) as mock_check:
            mock_check.return_value = HealthReport(
                status=ServiceStatus.DEGRADED,
                mode="local",
                version="0.1.0",
                services=[
                    ServiceHealth(name="ollama", status=ServiceStatus.UNAVAILABLE),
                ],
            )
            resp = await client.get("/health")

        assert resp.status_code == 200
        assert resp.json()["status"] == "degraded"

    @pytest.mark.asyncio
    async def test_health_includes_services(self, client: AsyncClient) -> None:
        """Service list is present in the response body."""
        svc = ServiceHealth(name="qdrant", status=ServiceStatus.OK, latency_ms=1.5)
        with patch(
            "codeanalyzer.health.DefaultHealthProvider.check",
            new_callable=AsyncMock,
        ) as mock_check:
            mock_check.return_value = HealthReport(
                status=ServiceStatus.OK,
                mode="local",
                version="0.1.0",
                services=[svc],
            )
            resp = await client.get("/health")

        body = resp.json()
        assert isinstance(body["services"], list)
        assert body["services"][0]["name"] == "qdrant"


# ── HealthReport dataclass ────────────────────────────────────────────────────


class TestHealthReport:
    """Unit tests for the HealthReport dataclass."""

    def test_is_healthy_ok(self) -> None:
        report = HealthReport(status=ServiceStatus.OK, mode="local")
        assert report.is_healthy is True

    def test_is_healthy_degraded(self) -> None:
        report = HealthReport(status=ServiceStatus.DEGRADED, mode="local")
        assert report.is_healthy is False

    def test_to_dict_keys(self) -> None:
        report = HealthReport(status=ServiceStatus.OK, mode="auto", version="0.1.0")
        d = report.to_dict()
        assert set(d.keys()) == {"status", "mode", "version", "services"}

    def test_to_dict_status_is_string(self) -> None:
        """ServiceStatus enum values must be serialized to plain strings."""
        report = HealthReport(status=ServiceStatus.OK, mode="local")
        assert report.to_dict()["status"] == "ok"
