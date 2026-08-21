"""Tests for the parse service and dispatcher."""
from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

PY_FIXTURE = Path(__file__).parent / "fixtures" / "py_repo" / "src"
TS_FIXTURE = Path(__file__).parent / "fixtures" / "ts_repo" / "src"


async def _make_store() -> object:
    from codeanalyzer.db.session import reset_engine
    from codeanalyzer.metadata.sqlite_store import SQLiteMetadataStore
    tmp = tempfile.mktemp(suffix=".db")
    reset_engine(tmp)
    store = SQLiteMetadataStore()
    await store.initialize()
    return store


class TestDispatcher:
    def test_python_file_dispatched(self):
        from codeanalyzer.parsers.dispatcher import get_parser
        p = get_parser(Path("foo.py"))
        assert p.language == "python"

    def test_typescript_file_dispatched(self):
        from codeanalyzer.parsers.dispatcher import get_parser
        p = get_parser(Path("foo.ts"))
        assert p.language == "typescript"

    def test_tsx_file_dispatched(self):
        from codeanalyzer.parsers.dispatcher import get_parser
        p = get_parser(Path("foo.tsx"))
        assert p.language == "typescript"

    def test_unknown_extension_returns_plain_parser(self):
        from codeanalyzer.parsers.dispatcher import get_parser
        p = get_parser(Path("foo.xyz"))
        assert p.language == "unknown"

    def test_parse_file_convenience(self):
        from codeanalyzer.parsers.dispatcher import parse_file
        fp = PY_FIXTURE / "utils.py"
        result = parse_file(fp, fp.read_text())
        assert result.entity_count() > 0

    def test_parse_file_on_bad_input_returns_result_not_exception(self):
        from codeanalyzer.parsers.dispatcher import parse_file
        result = parse_file(Path("broken.py"), "def (((")
        # Should not raise; may have parse errors captured in result.errors
        assert result is not None


class TestParseService:
    @pytest.mark.asyncio
    async def test_parse_python_fixture_returns_stats(self):
        from codeanalyzer.parsers.parse_service import parse_repository
        store = await _make_store()
        stats = await parse_repository(PY_FIXTURE.parent, store)
        assert stats.files_parsed >= 5
        assert stats.entities_upserted >= 20
        assert stats.relationships_upserted >= 5

    @pytest.mark.asyncio
    async def test_parse_ts_fixture_returns_stats(self):
        from codeanalyzer.parsers.parse_service import parse_repository
        store = await _make_store()
        stats = await parse_repository(TS_FIXTURE.parent, store)
        assert stats.files_parsed >= 8
        assert stats.entities_upserted >= 15

    @pytest.mark.asyncio
    async def test_parse_creates_class_entities(self):
        from codeanalyzer.parsers.parse_service import parse_repository
        store = await _make_store()
        stats = await parse_repository(PY_FIXTURE.parent, store)
        classes = await store.list_entities(
            "class",
            filters={"repository_id": stats.repository_id},
            limit=200,
        )
        assert len(classes) >= 5, f"Expected >=5 classes, got {len(classes)}"

    @pytest.mark.asyncio
    async def test_parse_creates_function_entities(self):
        from codeanalyzer.parsers.parse_service import parse_repository
        store = await _make_store()
        stats = await parse_repository(PY_FIXTURE.parent, store)
        functions = await store.list_entities(
            "function",
            filters={"repository_id": stats.repository_id},
            limit=200,
        )
        assert len(functions) >= 10, f"Expected >=10 functions, got {len(functions)}"

    @pytest.mark.asyncio
    async def test_parse_creates_relationships(self):
        from codeanalyzer.parsers.parse_service import parse_repository
        store = await _make_store()
        stats = await parse_repository(PY_FIXTURE.parent, store)
        rels = await store.list_relationships(
            repository_id=stats.repository_id, limit=200
        )
        assert len(rels) >= 5, f"Expected >=5 relationships, got {len(rels)}"

    @pytest.mark.asyncio
    async def test_every_entity_has_source_file(self):
        from codeanalyzer.parsers.parse_service import parse_repository
        store = await _make_store()
        stats = await parse_repository(PY_FIXTURE.parent, store)
        classes = await store.list_entities(
            "class",
            filters={"repository_id": stats.repository_id},
            limit=200,
        )
        for ent in classes:
            assert ent.get("source_file"), f"Missing source_file on {ent}"

    @pytest.mark.asyncio
    async def test_second_parse_skips_unchanged(self):
        from codeanalyzer.parsers.parse_service import parse_repository
        # Both calls must share the SAME store instance (same DB) for hashes to persist
        store = await _make_store()
        stats1 = await parse_repository(PY_FIXTURE.parent, store)
        assert stats1.files_parsed >= 5
        stats2 = await parse_repository(PY_FIXTURE.parent, store)
        assert stats2.files_parsed == 0
        assert stats2.files_skipped_unchanged >= stats1.files_parsed

    @pytest.mark.asyncio
    async def test_parse_ts_creates_hooks(self):
        from codeanalyzer.parsers.parse_service import parse_repository
        store = await _make_store()
        stats = await parse_repository(TS_FIXTURE.parent, store)
        hooks = await store.list_entities(
            "hook",
            filters={"repository_id": stats.repository_id},
            limit=200,
        )
        assert len(hooks) >= 3, f"Expected >=3 hooks, got {len(hooks)}"

    @pytest.mark.asyncio
    async def test_parse_ts_creates_components(self):
        from codeanalyzer.parsers.parse_service import parse_repository
        store = await _make_store()
        stats = await parse_repository(TS_FIXTURE.parent, store)
        components = await store.list_entities(
            "component",
            filters={"repository_id": stats.repository_id},
            limit=200,
        )
        assert len(components) >= 3, f"Expected >=3 components, got {len(components)}"

    @pytest.mark.asyncio
    async def test_secret_file_not_parsed(self):
        import shutil

        from codeanalyzer.parsers.parse_service import parse_repository

        with tempfile.TemporaryDirectory() as tmpdir:
            repo = Path(tmpdir) / "repo"
            shutil.copytree(str(PY_FIXTURE.parent), str(repo))
            (repo / "src" / ".env").write_text("SECRET_KEY=super_secret_value_here_1234\n")
            store = await _make_store()
            stats = await parse_repository(repo, store)
            assert stats.files_skipped_secret >= 1


class TestEntitiesEndpoint:
    @pytest.mark.asyncio
    async def test_list_entities_returns_200(self, client):
        from unittest.mock import AsyncMock, patch
        with patch(
            "codeanalyzer.api.v1.entities._store.list_entities",
            new_callable=AsyncMock, return_value=[],
        ), patch(
            "codeanalyzer.api.v1.entities._store.initialize",
            new_callable=AsyncMock,
        ):
            resp = await client.get("/api/v1/entities?type=function")
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_list_entities_invalid_type_returns_400(self, client):
        resp = await client.get("/api/v1/entities?type=nonexistent_type")
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_list_relationships_returns_200(self, client):
        from unittest.mock import AsyncMock, patch
        with patch(
            "codeanalyzer.api.v1.entities._store.list_relationships",
            new_callable=AsyncMock, return_value=[],
        ), patch(
            "codeanalyzer.api.v1.entities._store.initialize",
            new_callable=AsyncMock,
        ):
            resp = await client.get("/api/v1/relationships")
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_parse_endpoint_invalid_path_returns_400(self, client):
        resp = await client.post(
            "/api/v1/repositories/parse",
            json={"path": "/nonexistent/repo/path"},
        )
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_parse_endpoint_valid_path(self, client):
        import os

        from codeanalyzer.db.session import reset_engine
        tmp_db = tempfile.mktemp(suffix=".db")
        reset_engine(tmp_db)
        try:
            resp = await client.post(
                "/api/v1/repositories/parse",
                json={"path": str(PY_FIXTURE.parent), "branch": "main"},
            )
            assert resp.status_code == 200
            body = resp.json()
            assert "entities_upserted" in body
            assert body["files_parsed"] >= 1
        finally:
            reset_engine()
            if os.path.exists(tmp_db):
                os.unlink(tmp_db)
