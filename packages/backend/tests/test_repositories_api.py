"""Tests for /api/v1/repositories and /api/v1/files endpoints."""

from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient

FIXTURE_REPO = Path(__file__).parent / "fixtures" / "simple_repo"


class TestRepositoriesEndpoint:
    @pytest.mark.asyncio
    async def test_list_repositories_empty(self, client: AsyncClient) -> None:
        """Returns empty list when no repos have been scanned."""
        with (
            patch(
                "codeanalyzer.api.v1.repositories._store.list_entities",
                new_callable=AsyncMock,
                return_value=[],
            ),
            patch(
                "codeanalyzer.api.v1.repositories._store.initialize",
                new_callable=AsyncMock,
            ),
        ):
            resp = await client.get("/api/v1/repositories")
        assert resp.status_code == 200
        assert resp.json() == []

    @pytest.mark.asyncio
    async def test_list_repositories_returns_data(self, client: AsyncClient) -> None:
        fake_repo = {
            "id": "repo-abc",
            "name": "myrepo",
            "path": "/tmp/myrepo",
            "branch": "main",
            "commit_hash": "",
            "scanned_at": None,
            "repository_id": "repo-abc",
            "content_hash": "",
            "confidence": 1.0,
        }
        with (
            patch(
                "codeanalyzer.api.v1.repositories._store.list_entities",
                new_callable=AsyncMock,
                return_value=[fake_repo],
            ),
            patch(
                "codeanalyzer.api.v1.repositories._store.initialize",
                new_callable=AsyncMock,
            ),
        ):
            resp = await client.get("/api/v1/repositories")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["name"] == "myrepo"

    @pytest.mark.asyncio
    async def test_get_repository_not_found(self, client: AsyncClient) -> None:
        with (
            patch(
                "codeanalyzer.api.v1.repositories._store.get_entity",
                new_callable=AsyncMock,
                return_value=None,
            ),
            patch(
                "codeanalyzer.api.v1.repositories._store.initialize",
                new_callable=AsyncMock,
            ),
        ):
            resp = await client.get("/api/v1/repositories/does-not-exist")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_get_repository_found(self, client: AsyncClient) -> None:
        fake_repo = {
            "id": "repo-xyz",
            "name": "testrepo",
            "path": "/tmp/testrepo",
            "branch": "main",
            "commit_hash": "abc123",
            "scanned_at": None,
            "repository_id": "repo-xyz",
            "content_hash": "",
            "confidence": 1.0,
        }
        with (
            patch(
                "codeanalyzer.api.v1.repositories._store.get_entity",
                new_callable=AsyncMock,
                return_value=fake_repo,
            ),
            patch(
                "codeanalyzer.api.v1.repositories._store.initialize",
                new_callable=AsyncMock,
            ),
        ):
            resp = await client.get("/api/v1/repositories/repo-xyz")
        assert resp.status_code == 200
        assert resp.json()["name"] == "testrepo"

    @pytest.mark.asyncio
    async def test_scan_invalid_path_returns_400(self, client: AsyncClient) -> None:
        resp = await client.post(
            "/api/v1/repositories/scan",
            json={"path": "/absolutely/nonexistent/path/xyz"},
        )
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_scan_valid_path(self, client: AsyncClient) -> None:
        """Scan the fixture repo — verifies end-to-end through real scanner."""
        import os

        from codeanalyzer.db.session import reset_engine

        tmp_db = tempfile.mktemp(suffix=".db")
        reset_engine(tmp_db)
        try:
            resp = await client.post(
                "/api/v1/repositories/scan",
                json={"path": str(FIXTURE_REPO), "branch": "main"},
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["total_files"] > 0
            assert body["repository_id"].startswith("repo-")
        finally:
            reset_engine()
            if os.path.exists(tmp_db):
                os.unlink(tmp_db)


class TestFilesEndpoint:
    @pytest.mark.asyncio
    async def test_list_files_empty(self, client: AsyncClient) -> None:
        with (
            patch(
                "codeanalyzer.api.v1.repositories._store.list_entities",
                new_callable=AsyncMock,
                return_value=[],
            ),
            patch(
                "codeanalyzer.api.v1.repositories._store.initialize",
                new_callable=AsyncMock,
            ),
        ):
            resp = await client.get("/api/v1/files")
        assert resp.status_code == 200
        assert resp.json() == []

    @pytest.mark.asyncio
    async def test_list_files_filter_by_repo(self, client: AsyncClient) -> None:
        with (
            patch(
                "codeanalyzer.api.v1.repositories._store.list_entities",
                new_callable=AsyncMock,
                return_value=[],
            ) as mock_list,
            patch(
                "codeanalyzer.api.v1.repositories._store.initialize",
                new_callable=AsyncMock,
            ),
        ):
            resp = await client.get("/api/v1/files?repo=repo-123")
        assert resp.status_code == 200
        # Assert filter was passed to list_entities
        call_kwargs = mock_list.call_args
        assert call_kwargs.kwargs.get("filters", {}).get("repository_id") == "repo-123"

    @pytest.mark.asyncio
    async def test_get_file_not_found(self, client: AsyncClient) -> None:
        with (
            patch(
                "codeanalyzer.api.v1.repositories._store.get_entity",
                new_callable=AsyncMock,
                return_value=None,
            ),
            patch(
                "codeanalyzer.api.v1.repositories._store.initialize",
                new_callable=AsyncMock,
            ),
        ):
            resp = await client.get("/api/v1/files/nope")
        assert resp.status_code == 404
