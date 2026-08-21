"""Tests for the incremental file scanner (scanner/file_scanner.py).

All tests use an in-memory SQLite store so no filesystem DB is created.
The fixture repo at tests/fixtures/simple_repo/ is used as input.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import pytest

FIXTURE_REPO = Path(__file__).parent / "fixtures" / "simple_repo"


# ── Helpers ───────────────────────────────────────────────────────────────────


async def _make_store() -> Any:
    """Return an initialized SQLiteMetadataStore backed by a temp DB."""
    from codeanalyzer.db.session import reset_engine
    from codeanalyzer.metadata.sqlite_store import SQLiteMetadataStore

    # Each test gets its own temp DB file
    tmp = tempfile.mktemp(suffix=".db")
    reset_engine(tmp)
    store = SQLiteMetadataStore()
    await store.initialize()
    return store


# ── Scanner basic behaviour ───────────────────────────────────────────────────


class TestScanRepository:
    @pytest.mark.asyncio
    async def test_scan_returns_stats(self) -> None:
        from codeanalyzer.scanner.file_scanner import scan_repository

        store = await _make_store()
        stats = await scan_repository(FIXTURE_REPO, store, branch="main")
        assert stats.total_files > 0
        assert stats.repository_id.startswith("repo-")

    @pytest.mark.asyncio
    async def test_scan_creates_repository_entity(self) -> None:
        from codeanalyzer.scanner.file_scanner import scan_repository

        store = await _make_store()
        stats = await scan_repository(FIXTURE_REPO, store, branch="main")
        repo = await store.get_entity("repository", stats.repository_id)
        assert repo is not None
        assert repo["name"] == FIXTURE_REPO.name
        assert repo["branch"] == "main"

    @pytest.mark.asyncio
    async def test_scan_creates_file_entities(self) -> None:
        from codeanalyzer.scanner.file_scanner import scan_repository

        store = await _make_store()
        stats = await scan_repository(FIXTURE_REPO, store)
        files = await store.list_entities(
            "file",
            filters={"repository_id": stats.repository_id},
            limit=200,
        )
        assert len(files) > 0
        # Every file entity must have a path
        for f in files:
            assert f["path"] != ""

    @pytest.mark.asyncio
    async def test_scan_detects_python_language(self) -> None:
        from codeanalyzer.scanner.file_scanner import scan_repository

        store = await _make_store()
        stats = await scan_repository(FIXTURE_REPO, store)
        files = await store.list_entities(
            "file",
            filters={"repository_id": stats.repository_id},
            limit=200,
        )
        py_files = [f for f in files if f.get("language") == "python"]
        assert len(py_files) >= 2  # utils.py and models.py


# ── Incremental hash-skip logic ───────────────────────────────────────────────


class TestIncrementalScan:
    @pytest.mark.asyncio
    async def test_second_scan_skips_unchanged_files(self) -> None:
        from codeanalyzer.scanner.file_scanner import scan_repository

        store = await _make_store()
        stats1 = await scan_repository(FIXTURE_REPO, store)
        assert stats1.new_files > 0
        assert stats1.skipped_unchanged == 0

        # Second scan — nothing changed
        stats2 = await scan_repository(FIXTURE_REPO, store)
        assert stats2.new_files == 0
        assert stats2.updated_files == 0
        assert stats2.skipped_unchanged == stats1.new_files

    @pytest.mark.asyncio
    async def test_modified_file_is_rescanned(self) -> None:
        """Modifying a file content triggers an update on the next scan."""
        import shutil

        from codeanalyzer.scanner.file_scanner import scan_repository

        with tempfile.TemporaryDirectory() as tmpdir:
            repo = Path(tmpdir) / "testrepo"
            shutil.copytree(str(FIXTURE_REPO), str(repo))

            store = await _make_store()
            stats1 = await scan_repository(repo, store)
            assert stats1.new_files > 0

            # Modify a file
            target = repo / "src" / "utils.py"
            original = target.read_text()
            target.write_text(original + "\n# modified\n")

            stats2 = await scan_repository(repo, store)
            assert stats2.updated_files >= 1

    @pytest.mark.asyncio
    async def test_upsert_is_idempotent(self) -> None:
        """Upserting the same data twice produces exactly one row."""
        store = await _make_store()
        data = {
            "repository_id": "repo-abc",
            "branch": "main",
            "commit_hash": "",
            "content_hash": "aabbcc",
            "path": "src/foo.py",
            "language": "python",
            "size_bytes": 100,
            "is_binary": 0,
            "is_secret": 0,
        }
        await store.upsert_entity("file", "file-001", data)
        await store.upsert_entity("file", "file-001", data)  # second identical upsert

        rows = await store.list_entities("file", filters={"repository_id": "repo-abc"})
        assert len(rows) == 1
        assert rows[0]["id"] == "file-001"


# ── Secret redaction ──────────────────────────────────────────────────────────


class TestSecretRedaction:
    @pytest.mark.asyncio
    async def test_secret_env_file_not_stored_as_regular(self) -> None:
        """A .env file must be marked is_secret=1, not stored as a regular file."""
        import shutil

        from codeanalyzer.scanner.file_scanner import scan_repository

        with tempfile.TemporaryDirectory() as tmpdir:
            repo = Path(tmpdir) / "secretrepo"
            shutil.copytree(str(FIXTURE_REPO), str(repo))

            # Add a .env file
            (repo / ".env").write_text("DATABASE_PASSWORD=supersecret\nAPI_KEY=abc123\n")

            store = await _make_store()
            stats = await scan_repository(repo, store)

            # The .env file should be counted as a secret skip
            assert stats.skipped_secret >= 1

            # It should NOT appear as a non-secret file in the store
            all_files = await store.list_entities(
                "file", filters={"repository_id": stats.repository_id}, limit=200
            )
            env_files = [f for f in all_files if f["path"].endswith(".env")]
            # If stored at all, must be flagged as secret
            for f in env_files:
                assert f["is_secret"] == 1, "Secret file stored as non-secret!"

    @pytest.mark.asyncio
    async def test_file_with_aws_key_flagged_as_secret(self) -> None:
        import shutil

        from codeanalyzer.scanner.file_scanner import scan_repository

        with tempfile.TemporaryDirectory() as tmpdir:
            repo = Path(tmpdir) / "awsrepo"
            shutil.copytree(str(FIXTURE_REPO), str(repo))
            (repo / "src" / "config.py").write_text(
                "AWS_ACCESS_KEY_ID = 'AKIAIOSFODNN7EXAMPLE'\n"
                "AWS_SECRET_ACCESS_KEY = 'wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY'\n"
            )

            store = await _make_store()
            stats = await scan_repository(repo, store)
            assert stats.skipped_secret >= 1

            all_files = await store.list_entities(
                "file", filters={"repository_id": stats.repository_id}, limit=200
            )
            flagged = [f for f in all_files if "config.py" in f.get("path", "")]
            assert any(f["is_secret"] == 1 for f in flagged)


# ── MetadataStore unit tests ──────────────────────────────────────────────────


class TestSQLiteMetadataStore:
    @pytest.mark.asyncio
    async def test_upsert_and_get(self) -> None:
        store = await _make_store()
        await store.upsert_entity(
            "repository",
            "r1",
            {
                "repository_id": "r1",
                "name": "myrepo",
                "path": "/tmp/myrepo",
                "branch": "main",
                "commit_hash": "abc",
                "content_hash": "def",
            },
        )
        row = await store.get_entity("repository", "r1")
        assert row is not None
        assert row["name"] == "myrepo"

    @pytest.mark.asyncio
    async def test_get_nonexistent_returns_none(self) -> None:
        store = await _make_store()
        result = await store.get_entity("repository", "does-not-exist")
        assert result is None

    @pytest.mark.asyncio
    async def test_list_with_filter(self) -> None:
        store = await _make_store()
        for i in range(3):
            await store.upsert_entity(
                "file",
                f"f{i}",
                {
                    "repository_id": "repo-x",
                    "branch": "main",
                    "commit_hash": "",
                    "content_hash": f"hash{i}",
                    "path": f"src/file{i}.py",
                    "language": "python",
                    "size_bytes": 10,
                    "is_binary": 0,
                    "is_secret": 0,
                },
            )
        # Add a file from a different repo
        await store.upsert_entity(
            "file",
            "f-other",
            {
                "repository_id": "repo-y",
                "branch": "main",
                "commit_hash": "",
                "content_hash": "hashother",
                "path": "src/other.py",
                "language": "python",
                "size_bytes": 10,
                "is_binary": 0,
                "is_secret": 0,
            },
        )
        rows = await store.list_entities("file", filters={"repository_id": "repo-x"})
        assert len(rows) == 3
        assert all(r["repository_id"] == "repo-x" for r in rows)

    @pytest.mark.asyncio
    async def test_delete_repository_removes_all_entities(self) -> None:
        store = await _make_store()
        for i in range(2):
            await store.upsert_entity(
                "file",
                f"df{i}",
                {
                    "repository_id": "del-repo",
                    "branch": "main",
                    "commit_hash": "",
                    "content_hash": f"h{i}",
                    "path": f"f{i}.py",
                    "language": "python",
                    "size_bytes": 10,
                    "is_binary": 0,
                    "is_secret": 0,
                },
            )
        await store.delete_repository("del-repo")
        rows = await store.list_entities("file", filters={"repository_id": "del-repo"})
        assert rows == []

    @pytest.mark.asyncio
    async def test_get_content_hash(self) -> None:
        store = await _make_store()
        await store.upsert_entity(
            "file",
            "fhash1",
            {
                "repository_id": "r1",
                "branch": "main",
                "commit_hash": "",
                "content_hash": "myhash123",
                "path": "x.py",
                "language": "python",
                "size_bytes": 0,
                "is_binary": 0,
                "is_secret": 0,
            },
        )
        h = await store.get_content_hash("file", "fhash1")
        assert h == "myhash123"

    @pytest.mark.asyncio
    async def test_invalid_entity_type_raises(self) -> None:
        store = await _make_store()
        with pytest.raises(ValueError, match="Unknown entity_type"):
            await store.upsert_entity("nonexistent_type", "id1", {})
