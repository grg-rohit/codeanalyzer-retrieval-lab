"""Cloud sync — encrypted push/pull of a repository's graph delta.

"Graph delta" here means the entity + relationship rows in the MetadataStore
for a repository — the same rows graph.build_service.build_graph turns into
GraphNode/GraphEdge objects — that changed since the last sync. GraphStore
itself has no timestamp field to diff against, and adding one would ripple
through every GraphStore implementation, so this operates one layer down at
the MetadataStore, which already carries `updated_at` on every row.

Payloads are encrypted with AES-256-GCM before they ever leave the process;
CLOUD_SYNC_URL is the only network call this module makes. Conflicts are
resolved last-write-wins by comparing `updated_at`, and every conflict is
appended to a local JSONL log (settings.sync_conflict_log_path) so nothing
is silently overwritten without a trace.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import structlog
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from codeanalyzer.graph.build_service import NODE_ENTITY_TYPES
from codeanalyzer.providers.metadata_store import MetadataStore

logger = structlog.get_logger(__name__)

_NONCE_SIZE = 12  # AES-GCM standard nonce size


class SyncDisabledError(Exception):
    """Raised when CLOUD_SYNC_URL is not configured."""


# ── Encryption ──────────────────────────────────────────────────────────────


def derive_key(secret: str) -> bytes:
    """Derive a 32-byte AES-256 key from the configured secret key."""
    return hashlib.sha256(secret.encode("utf-8")).digest()


def encrypt_payload(data: dict[str, Any], key: bytes) -> bytes:
    """Encrypt *data* as AES-256-GCM. Returns nonce || ciphertext (tag included)."""
    plaintext = json.dumps(data).encode("utf-8")
    nonce = os.urandom(_NONCE_SIZE)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, None)
    return nonce + ciphertext


def decrypt_payload(blob: bytes, key: bytes) -> dict[str, Any]:
    """Reverse of encrypt_payload. Raises InvalidTag on a wrong key or tampering."""
    nonce, ciphertext = blob[:_NONCE_SIZE], blob[_NONCE_SIZE:]
    plaintext = AESGCM(key).decrypt(nonce, ciphertext, None)
    data: dict[str, Any] = json.loads(plaintext)
    return data


# ── Delta computation / application ──────────────────────────────────────────


@dataclass
class SyncConflict:
    entity_type: str
    entity_id: str
    local_updated_at: str | None
    remote_updated_at: str | None
    resolution: str  # "kept_local" | "applied_remote"


@dataclass
class SyncPushResult:
    repository_id: str
    entities_sent: int = 0
    relationships_sent: int = 0
    bytes_sent: int = 0


@dataclass
class SyncPullResult:
    repository_id: str
    entities_applied: int = 0
    relationships_applied: int = 0
    conflicts: list[SyncConflict] = field(default_factory=list)


def _row_updated_after(row: dict[str, Any], since: datetime) -> bool:
    raw = row.get("updated_at")
    if not raw:
        return True
    try:
        return datetime.fromisoformat(raw) > since
    except ValueError:
        return True


def _is_local_newer(local_row: dict[str, Any], remote_row: dict[str, Any]) -> bool:
    local_ts, remote_ts = local_row.get("updated_at"), remote_row.get("updated_at")
    if not local_ts or not remote_ts:
        return False
    try:
        return datetime.fromisoformat(local_ts) > datetime.fromisoformat(remote_ts)
    except ValueError:
        return False


async def compute_delta(
    store: MetadataStore,
    repository_id: str,
    *,
    tenant_id: str | None = None,
    since: datetime | None = None,
) -> dict[str, Any]:
    """Collect entities + relationships for *repository_id*, optionally only
    those changed after *since*.
    """
    entities: dict[str, list[dict[str, Any]]] = {}
    for entity_type in NODE_ENTITY_TYPES:
        try:
            rows = await store.list_entities(
                entity_type,
                filters={"repository_id": repository_id},
                tenant_id=tenant_id,
                limit=10000,
            )
        except ValueError:
            continue
        if since is not None:
            rows = [r for r in rows if _row_updated_after(r, since)]
        if rows:
            entities[entity_type] = rows

    relationships = await store.list_relationships(
        repository_id=repository_id, tenant_id=tenant_id, limit=50000
    )
    if since is not None:
        relationships = [r for r in relationships if _row_updated_after(r, since)]

    return {
        "repository_id": repository_id,
        "generated_at": datetime.now(UTC).isoformat(),
        "entities": entities,
        "relationships": relationships,
    }


async def apply_delta(
    store: MetadataStore,
    delta: dict[str, Any],
    *,
    tenant_id: str | None = None,
) -> tuple[int, int, list[SyncConflict]]:
    """Apply a remote delta to *store* with last-write-wins conflict resolution.

    Returns (entities_applied, relationships_applied, conflicts). A row only
    counts as a conflict when BOTH a local and a remote version exist — a
    remote row with no local counterpart is just a new insert.
    """
    conflicts: list[SyncConflict] = []
    entities_applied = 0
    relationships_applied = 0

    for entity_type, rows in delta.get("entities", {}).items():
        for remote_row in rows:
            entity_id = remote_row.get("id")
            if not entity_id:
                continue
            local_row = await store.get_entity(entity_type, entity_id, tenant_id=tenant_id)

            if local_row is not None and _is_local_newer(local_row, remote_row):
                conflicts.append(
                    SyncConflict(
                        entity_type=entity_type,
                        entity_id=entity_id,
                        local_updated_at=local_row.get("updated_at"),
                        remote_updated_at=remote_row.get("updated_at"),
                        resolution="kept_local",
                    )
                )
                continue

            await store.upsert_entity(entity_type, entity_id, remote_row, tenant_id=tenant_id)
            entities_applied += 1
            if local_row is not None:
                conflicts.append(
                    SyncConflict(
                        entity_type=entity_type,
                        entity_id=entity_id,
                        local_updated_at=local_row.get("updated_at"),
                        remote_updated_at=remote_row.get("updated_at"),
                        resolution="applied_remote",
                    )
                )

    for rel in delta.get("relationships", []):
        await store.upsert_relationship(
            rel["id"],
            rel["repository_id"],
            rel["source_entity"],
            rel["target_entity"],
            rel["relationship_type"],
            branch=rel.get("branch", "main"),
            commit_hash=rel.get("commit_hash", ""),
            source_file=rel.get("source_file"),
            confidence=rel.get("confidence", 1.0),
            extra=rel.get("extra"),
            tenant_id=tenant_id,
        )
        relationships_applied += 1

    return entities_applied, relationships_applied, conflicts


# ── Conflict log ──────────────────────────────────────────────────────────────


def append_conflict_log(conflicts: list[SyncConflict], *, log_path: str) -> None:
    if not conflicts:
        return
    path = Path(log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for c in conflicts:
            f.write(
                json.dumps(
                    {
                        "timestamp": datetime.now(UTC).isoformat(),
                        "entity_type": c.entity_type,
                        "entity_id": c.entity_id,
                        "local_updated_at": c.local_updated_at,
                        "remote_updated_at": c.remote_updated_at,
                        "resolution": c.resolution,
                    }
                )
                + "\n"
            )


# ── Push / pull ────────────────────────────────────────────────────────────


async def push_sync(
    store: MetadataStore,
    repository_id: str,
    *,
    secret_key: str,
    cloud_url: str,
    tenant_id: str | None = None,
    since: datetime | None = None,
) -> SyncPushResult:
    if not cloud_url:
        raise SyncDisabledError("CLOUD_SYNC_URL is not configured — sync is disabled")

    delta = await compute_delta(store, repository_id, tenant_id=tenant_id, since=since)
    encrypted = encrypt_payload(delta, derive_key(secret_key))

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            cloud_url,
            content=encrypted,
            headers={
                "Content-Type": "application/octet-stream",
                "X-Repository-Id": repository_id,
            },
        )
        resp.raise_for_status()

    logger.info(
        "sync_push_complete",
        repository_id=repository_id,
        entities=sum(len(v) for v in delta["entities"].values()),
        relationships=len(delta["relationships"]),
        bytes_sent=len(encrypted),
    )
    return SyncPushResult(
        repository_id=repository_id,
        entities_sent=sum(len(v) for v in delta["entities"].values()),
        relationships_sent=len(delta["relationships"]),
        bytes_sent=len(encrypted),
    )


async def pull_sync(
    store: MetadataStore,
    repository_id: str,
    *,
    secret_key: str,
    cloud_url: str,
    tenant_id: str | None = None,
    conflict_log_path: str,
) -> SyncPullResult:
    if not cloud_url:
        raise SyncDisabledError("CLOUD_SYNC_URL is not configured — sync is disabled")

    key = derive_key(secret_key)
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(cloud_url, params={"repository_id": repository_id})
        resp.raise_for_status()
        encrypted = resp.content

    delta = decrypt_payload(encrypted, key)
    entities_applied, relationships_applied, conflicts = await apply_delta(
        store, delta, tenant_id=tenant_id
    )

    if conflicts:
        logger.warning(
            "sync_conflicts_detected", repository_id=repository_id, count=len(conflicts)
        )
        append_conflict_log(conflicts, log_path=conflict_log_path)

    return SyncPullResult(
        repository_id=repository_id,
        entities_applied=entities_applied,
        relationships_applied=relationships_applied,
        conflicts=conflicts,
    )
