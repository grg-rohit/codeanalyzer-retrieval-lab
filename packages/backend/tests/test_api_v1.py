"""Tests for the /api/v1 router."""

from __future__ import annotations

import pytest
from httpx import AsyncClient


class TestApiV1Status:
    """GET /api/v1/status smoke tests."""

    @pytest.mark.asyncio
    async def test_status_200(self, client: AsyncClient) -> None:
        resp = await client.get("/api/v1/status")
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_status_body(self, client: AsyncClient) -> None:
        body = (await client.get("/api/v1/status")).json()
        assert body.get("status") == "ok"
        assert body.get("version") == "v1"

    @pytest.mark.asyncio
    async def test_openapi_schema_reachable(self, client: AsyncClient) -> None:
        """OpenAPI JSON schema is generated and reachable."""
        resp = await client.get("/api/openapi.json")
        assert resp.status_code == 200
        schema = resp.json()
        assert schema["info"]["title"] == "CodeAnalyzer"
