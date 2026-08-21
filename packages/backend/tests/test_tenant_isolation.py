"""Multi-tenant isolation tests — Phase 7 acceptance criterion:
"Two tenants each scanning a different repo cannot see each other's data."
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

from codeanalyzer.db.session import reset_engine
from codeanalyzer.metadata.sqlite_store import SQLiteMetadataStore
from codeanalyzer.scanner.file_scanner import scan_repository

FIXTURE_REPO = Path(__file__).parent / "fixtures" / "simple_repo"


@pytest.mark.asyncio
class TestTenantIsolation:
    async def test_two_tenants_scanning_different_repos_are_isolated(self) -> None:
        tmp_db = tempfile.mktemp(suffix=".db")
        reset_engine(tmp_db)
        try:
            store = SQLiteMetadataStore()
            await store.initialize()

            stats_a = await scan_repository(FIXTURE_REPO, store, tenant_id="tenant-a")

            # Tenant B scans a different (temp, empty-ish) directory.
            with tempfile.TemporaryDirectory() as other_repo:
                (Path(other_repo) / "readme.txt").write_text("hello from tenant B")
                stats_b = await scan_repository(
                    Path(other_repo), store, tenant_id="tenant-b"
                )

            # Tenant A cannot see tenant B's repository, and vice versa.
            repos_a = await store.list_entities("repository", tenant_id="tenant-a")
            repos_b = await store.list_entities("repository", tenant_id="tenant-b")
            repo_ids_a = {r["id"] for r in repos_a}
            repo_ids_b = {r["id"] for r in repos_b}
            assert stats_a.repository_id in repo_ids_a
            assert stats_a.repository_id not in repo_ids_b
            assert stats_b.repository_id in repo_ids_b
            assert stats_b.repository_id not in repo_ids_a

            # Tenant A's file listing never includes tenant B's files.
            files_a = await store.list_entities("file", tenant_id="tenant-a")
            files_b = await store.list_entities("file", tenant_id="tenant-b")
            assert files_a, "tenant A should have scanned files"
            assert files_b, "tenant B should have scanned files"
            assert {f["id"] for f in files_a}.isdisjoint({f["id"] for f in files_b})
        finally:
            reset_engine()
            if os.path.exists(tmp_db):
                os.unlink(tmp_db)

    async def test_get_entity_scoped_to_tenant_returns_none_for_other_tenant(self) -> None:
        tmp_db = tempfile.mktemp(suffix=".db")
        reset_engine(tmp_db)
        try:
            store = SQLiteMetadataStore()
            await store.initialize()
            await store.upsert_entity(
                "repository",
                "repo-shared-id",
                {"repository_id": "repo-shared-id", "name": "r", "path": "/x"},
                tenant_id="tenant-a",
            )
            # Tenant B asking for the same id sees nothing.
            entity = await store.get_entity(
                "repository", "repo-shared-id", tenant_id="tenant-b"
            )
            assert entity is None
            # Tenant A can see it.
            entity_a = await store.get_entity(
                "repository", "repo-shared-id", tenant_id="tenant-a"
            )
            assert entity_a is not None
        finally:
            reset_engine()
            if os.path.exists(tmp_db):
                os.unlink(tmp_db)

    async def test_unscoped_read_sees_all_tenants(self) -> None:
        """tenant_id=None is the legacy/unscoped path used by internal tooling."""
        tmp_db = tempfile.mktemp(suffix=".db")
        reset_engine(tmp_db)
        try:
            store = SQLiteMetadataStore()
            await store.initialize()
            await store.upsert_entity(
                "repository",
                "repo-1",
                {"repository_id": "repo-1", "name": "r1", "path": "/x"},
                tenant_id="tenant-a",
            )
            await store.upsert_entity(
                "repository",
                "repo-2",
                {"repository_id": "repo-2", "name": "r2", "path": "/y"},
                tenant_id="tenant-b",
            )
            all_repos = await store.list_entities("repository", tenant_id=None)
            assert {r["id"] for r in all_repos} >= {"repo-1", "repo-2"}
        finally:
            reset_engine()
            if os.path.exists(tmp_db):
                os.unlink(tmp_db)
