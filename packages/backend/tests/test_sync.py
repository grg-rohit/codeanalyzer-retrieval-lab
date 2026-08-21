"""Tests for sync/cloud_sync.py — Phase 8 acceptance criteria:
4. Sync payload on the wire is AES-256-GCM encrypted.
Plus: last-write-wins conflict resolution and the conflict log.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from codeanalyzer.sync.cloud_sync import (
    SyncConflict,
    SyncDisabledError,
    append_conflict_log,
    apply_delta,
    compute_delta,
    decrypt_payload,
    derive_key,
    encrypt_payload,
    pull_sync,
    push_sync,
)

SECRET = "test-secret-key-that-is-long-enough-32c"


class TestEncryption:
    def test_roundtrip(self) -> None:
        key = derive_key(SECRET)
        data = {"repository_id": "repo-1", "entities": {"class": [{"id": "c1", "name": "Foo"}]}}
        blob = encrypt_payload(data, key)
        assert decrypt_payload(blob, key) == data

    def test_wire_payload_does_not_contain_plaintext(self) -> None:
        key = derive_key(SECRET)
        data = {"repository_id": "repo-secret-name", "entities": {"class": [{"name": "SuperSecretClassName"}]}}
        blob = encrypt_payload(data, key)
        assert b"repo-secret-name" not in blob
        assert b"SuperSecretClassName" not in blob

    def test_different_nonce_each_call(self) -> None:
        key = derive_key(SECRET)
        blob1 = encrypt_payload({"x": 1}, key)
        blob2 = encrypt_payload({"x": 1}, key)
        assert blob1 != blob2  # random nonce -> different ciphertext for same plaintext

    def test_wrong_key_fails_to_decrypt(self) -> None:
        from cryptography.exceptions import InvalidTag

        blob = encrypt_payload({"x": 1}, derive_key(SECRET))
        with pytest.raises(InvalidTag):
            decrypt_payload(blob, derive_key("a-completely-different-secret-key-32c"))

    def test_derive_key_is_32_bytes(self) -> None:
        assert len(derive_key(SECRET)) == 32


class _FakeStore:
    """Minimal in-memory MetadataStore stand-in for delta/conflict tests."""

    def __init__(self) -> None:
        self.entities: dict[tuple[str, str], dict] = {}
        self.relationships: list[dict] = []

    async def initialize(self) -> None:
        pass

    async def close(self) -> None:
        pass

    async def upsert_entity(self, entity_type, entity_id, data, *, tenant_id=None):
        self.entities[(entity_type, entity_id)] = {**data, "id": entity_id}

    async def get_entity(self, entity_type, entity_id, *, tenant_id=None):
        return self.entities.get((entity_type, entity_id))

    async def list_entities(self, entity_type, *, filters=None, tenant_id=None, limit=100, offset=0):
        rows = [
            v for (etype, _eid), v in self.entities.items()
            if etype == entity_type
            and (not filters or all(v.get(k) == val for k, val in filters.items()))
        ]
        return rows[:limit]

    async def delete_entity(self, entity_type, entity_id, *, tenant_id=None):
        self.entities.pop((entity_type, entity_id), None)

    async def delete_repository(self, repository_id, *, tenant_id=None):
        pass

    async def get_content_hash(self, entity_type, entity_id, *, tenant_id=None):
        row = self.entities.get((entity_type, entity_id))
        return row.get("content_hash") if row else None

    async def upsert_relationship(self, rel_id, repository_id, source_entity, target_entity,
                                   relationship_type, **kwargs):
        self.relationships.append({
            "id": rel_id, "repository_id": repository_id,
            "source_entity": source_entity, "target_entity": target_entity,
            "relationship_type": relationship_type,
        })

    async def list_relationships(self, repository_id=None, *, relationship_type=None,
                                  source_entity=None, tenant_id=None, limit=100, offset=0):
        return [r for r in self.relationships if not repository_id or r["repository_id"] == repository_id]

    async def is_available(self) -> bool:
        return True


class TestComputeDelta:
    @pytest.mark.asyncio
    async def test_collects_entities_and_relationships_for_repo(self) -> None:
        store = _FakeStore()
        await store.upsert_entity("class", "c1", {"repository_id": "repo-1", "name": "Foo"})
        await store.upsert_entity("class", "c2", {"repository_id": "repo-2", "name": "Bar"})
        await store.upsert_relationship("r1", "repo-1", "c1", "c1.method", "DEFINES")

        delta = await compute_delta(store, "repo-1")

        assert [e["id"] for e in delta["entities"]["class"]] == ["c1"]
        assert len(delta["relationships"]) == 1

    @pytest.mark.asyncio
    async def test_since_filter_excludes_older_rows(self) -> None:
        from datetime import UTC, datetime, timedelta

        store = _FakeStore()
        old_ts = (datetime.now(UTC) - timedelta(days=1)).isoformat()
        new_ts = datetime.now(UTC).isoformat()
        await store.upsert_entity("class", "old", {"repository_id": "repo-1", "updated_at": old_ts})
        await store.upsert_entity("class", "new", {"repository_id": "repo-1", "updated_at": new_ts})

        cutoff = datetime.now(UTC) - timedelta(hours=1)
        delta = await compute_delta(store, "repo-1", since=cutoff)

        ids = [e["id"] for e in delta["entities"]["class"]]
        assert "new" in ids
        assert "old" not in ids


class TestApplyDeltaConflicts:
    @pytest.mark.asyncio
    async def test_new_remote_row_is_applied_without_conflict(self) -> None:
        store = _FakeStore()
        delta = {"entities": {"class": [{"id": "c1", "repository_id": "repo-1", "name": "Foo"}]},
                 "relationships": []}

        applied, _, conflicts = await apply_delta(store, delta)

        assert applied == 1
        assert conflicts == []
        assert store.entities[("class", "c1")]["name"] == "Foo"

    @pytest.mark.asyncio
    async def test_newer_remote_wins_over_older_local(self) -> None:
        from datetime import UTC, datetime, timedelta

        store = _FakeStore()
        old_ts = (datetime.now(UTC) - timedelta(days=1)).isoformat()
        new_ts = datetime.now(UTC).isoformat()
        await store.upsert_entity("class", "c1", {"repository_id": "repo-1", "name": "OldName", "updated_at": old_ts})

        delta = {"entities": {"class": [
            {"id": "c1", "repository_id": "repo-1", "name": "NewName", "updated_at": new_ts}
        ]}, "relationships": []}

        applied, _, conflicts = await apply_delta(store, delta)

        assert applied == 1
        assert store.entities[("class", "c1")]["name"] == "NewName"
        assert len(conflicts) == 1
        assert conflicts[0].resolution == "applied_remote"

    @pytest.mark.asyncio
    async def test_newer_local_is_kept_over_older_remote(self) -> None:
        from datetime import UTC, datetime, timedelta

        store = _FakeStore()
        new_ts = datetime.now(UTC).isoformat()
        old_ts = (datetime.now(UTC) - timedelta(days=1)).isoformat()
        await store.upsert_entity("class", "c1", {"repository_id": "repo-1", "name": "LocalWins", "updated_at": new_ts})

        delta = {"entities": {"class": [
            {"id": "c1", "repository_id": "repo-1", "name": "RemoteLoses", "updated_at": old_ts}
        ]}, "relationships": []}

        applied, _, conflicts = await apply_delta(store, delta)

        assert applied == 0
        assert store.entities[("class", "c1")]["name"] == "LocalWins"
        assert len(conflicts) == 1
        assert conflicts[0].resolution == "kept_local"


class TestConflictLog:
    def test_append_writes_jsonl_entries(self) -> None:
        conflicts = [
            SyncConflict("class", "c1", "2026-01-01T00:00:00", "2026-01-02T00:00:00", "applied_remote"),
            SyncConflict("function", "f1", "2026-01-03T00:00:00", "2026-01-01T00:00:00", "kept_local"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            log_path = str(Path(tmp) / "conflicts.jsonl")
            append_conflict_log(conflicts, log_path=log_path)

            lines = Path(log_path).read_text().strip().splitlines()
            assert len(lines) == 2
            first = json.loads(lines[0])
            assert first["entity_id"] == "c1"
            assert first["resolution"] == "applied_remote"

    def test_append_with_no_conflicts_does_not_create_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = str(Path(tmp) / "conflicts.jsonl")
            append_conflict_log([], log_path=log_path)
            assert not Path(log_path).exists()


class TestPushPull:
    @pytest.mark.asyncio
    async def test_push_disabled_without_cloud_url(self) -> None:
        store = _FakeStore()
        with pytest.raises(SyncDisabledError):
            await push_sync(store, "repo-1", secret_key=SECRET, cloud_url="")

    @pytest.mark.asyncio
    async def test_pull_disabled_without_cloud_url(self) -> None:
        store = _FakeStore()
        with pytest.raises(SyncDisabledError):
            await pull_sync(
                store, "repo-1", secret_key=SECRET, cloud_url="", conflict_log_path="/tmp/x.jsonl"
            )

    @pytest.mark.asyncio
    async def test_push_sends_encrypted_bytes_not_json(self) -> None:
        store = _FakeStore()
        await store.upsert_entity("class", "c1", {"repository_id": "repo-1", "name": "SecretClassName"})

        captured = {}

        async def fake_post(self, url, *, content=None, headers=None, **kwargs):
            captured["url"] = url
            captured["content"] = content
            captured["headers"] = headers
            resp = AsyncMock()
            resp.raise_for_status = lambda: None
            return resp

        with patch("httpx.AsyncClient.post", new=fake_post):
            result = await push_sync(
                store, "repo-1", secret_key=SECRET, cloud_url="https://cloud.example/sync"
            )

        assert result.entities_sent == 1
        # The wire payload must not be parseable as JSON (it's raw AES-GCM bytes)
        # and must not contain the plaintext entity name.
        with pytest.raises((UnicodeDecodeError, json.JSONDecodeError)):
            json.loads(captured["content"])
        assert b"SecretClassName" not in captured["content"]
        assert captured["headers"]["Content-Type"] == "application/octet-stream"

    @pytest.mark.asyncio
    async def test_pull_decrypts_and_applies_with_conflict_log(self) -> None:
        from codeanalyzer.sync.cloud_sync import derive_key, encrypt_payload

        store = _FakeStore()
        key = derive_key(SECRET)
        remote_delta = {
            "repository_id": "repo-1",
            "entities": {"class": [{"id": "c1", "repository_id": "repo-1", "name": "FromCloud"}]},
            "relationships": [],
        }
        encrypted = encrypt_payload(remote_delta, key)

        async def fake_get(self, url, *, params=None, **kwargs):
            resp = AsyncMock()
            resp.raise_for_status = lambda: None
            resp.content = encrypted
            return resp

        with tempfile.TemporaryDirectory() as tmp:
            log_path = str(Path(tmp) / "conflicts.jsonl")
            with patch("httpx.AsyncClient.get", new=fake_get):
                result = await pull_sync(
                    store,
                    "repo-1",
                    secret_key=SECRET,
                    cloud_url="https://cloud.example/sync",
                    conflict_log_path=log_path,
                )

            assert result.entities_applied == 1
            assert store.entities[("class", "c1")]["name"] == "FromCloud"
            assert result.conflicts == []
            assert not Path(log_path).exists()  # no conflicts -> no log file
