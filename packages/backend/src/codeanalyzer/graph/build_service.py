"""Graph build service — scan + parse + populate graph store in one shot.

Converts every entity and relationship from the metadata store into GraphNodes
and GraphEdges, then upserts them into the configured GraphStore.

All 36 relationship types from master.txt are handled; unknown types are
stored verbatim so no data is dropped as the system evolves.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import structlog

from codeanalyzer.parsers.parse_service import parse_repository
from codeanalyzer.providers.graph_store import GraphEdge, GraphNode, GraphStore
from codeanalyzer.providers.metadata_store import MetadataStore
from codeanalyzer.scanner.file_scanner import scan_repository

logger = structlog.get_logger(__name__)

# All entity types that should appear as graph nodes
NODE_ENTITY_TYPES = [
    "repository", "branch", "commit", "pull_request",
    "directory", "file", "module", "package", "external_package",
    "class", "interface", "function", "method", "variable",
    "component", "hook", "endpoint", "controller", "service",
    "event", "queue", "model", "table", "column", "migration",
    "serializer", "schema", "configuration", "environment_variable", "test",
]


def _sha256_short(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:24]


def _node_id(entity_type: str, entity_id: str) -> str:
    return f"{entity_type[:4]}-{_sha256_short(entity_id)}"


def _repo_id(repo_path: Path) -> str:
    return "repo-" + _sha256_short(str(repo_path.resolve()))[:16]


@dataclass
class BuildStats:
    repository_id: str = ""
    files_scanned: int = 0
    files_parsed: int = 0
    nodes_upserted: int = 0
    edges_upserted: int = 0
    edges_unresolved: int = 0
    errors: int = 0
    error_details: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if k != "error_details"}


async def build_graph(
    repo_path: Path,
    meta_store: MetadataStore,
    graph_store: GraphStore,
    *,
    branch: str = "main",
    commit_hash: str = "",
    skip_scan: bool = False,
    skip_parse: bool = False,
    tenant_id: str | None = None,
) -> BuildStats:
    """Run scan → parse → graph population for *repo_path*.

    Args:
        repo_path: Root directory of the repository to analyse.
        meta_store: Metadata store where entities/relationships are persisted.
        graph_store: Graph store to populate with nodes and edges.
        branch: Branch name to record on every entity.
        commit_hash: Commit SHA to record (optional).
        skip_scan: Skip the file-scan step (use existing metadata).
        skip_parse: Skip the parse step (use existing metadata).
        tenant_id: Tenant to scope every read/write to (Phase 7).
    """
    repo_path = repo_path.resolve()
    stats = BuildStats(repository_id=_repo_id(repo_path))

    await meta_store.initialize()
    await graph_store.initialize()

    # ── 1. Scan ───────────────────────────────────────────────────────────────
    if not skip_scan:
        scan_stats = await scan_repository(
            repo_path, meta_store, branch=branch, commit_hash=commit_hash, tenant_id=tenant_id
        )
        stats.files_scanned = scan_stats.total_files

    # ── 2. Parse ──────────────────────────────────────────────────────────────
    if not skip_parse:
        parse_stats = await parse_repository(
            repo_path, meta_store, branch=branch, commit_hash=commit_hash, tenant_id=tenant_id
        )
        stats.files_parsed = parse_stats.files_parsed

    repository_id = stats.repository_id

    # ── 3. Entities → nodes ───────────────────────────────────────────────────
    # Relationships reference entities by qualified_name/name (as produced by
    # the parsers), not by the hashed entity id used to key graph nodes - so a
    # lookup is built here to resolve edge endpoints in step 4. qualified_name
    # is preferred (more specific); name is a fallback for the first entity
    # seen with that bare name, so it can be ambiguous across files/types.
    qname_to_id: dict[str, str] = {}
    name_to_id: dict[str, str] = {}

    for entity_type in NODE_ENTITY_TYPES:
        try:
            rows = await meta_store.list_entities(
                entity_type,
                filters={"repository_id": repository_id},
                limit=10000,
                tenant_id=tenant_id,
            )
        except ValueError:
            continue  # entity type not in MODEL_MAP (shouldn't happen)

        for row in rows:
            entity_id = row.get("id", "")
            if not entity_id:
                continue
            qualified_name = row.get("qualified_name")
            if qualified_name:
                qname_to_id.setdefault(qualified_name, entity_id)
            name = row.get("name")
            if name:
                name_to_id.setdefault(name, entity_id)
            props: dict[str, Any] = {
                k: v for k, v in row.items()
                if k not in ("id", "repository_id", "branch", "commit_hash",
                             "content_hash", "confidence", "created_at", "updated_at")
                and v is not None
            }
            node = GraphNode(
                id=entity_id,
                entity_type=entity_type,
                properties=props,
                repository_id=repository_id,
                branch=branch,
                commit=commit_hash,
                content_hash=row.get("content_hash", ""),
                confidence=float(row.get("confidence", 1.0)),
            )
            try:
                await graph_store.upsert_node(node)
                stats.nodes_upserted += 1
            except Exception as exc:
                stats.errors += 1
                stats.error_details.append(f"node upsert {entity_id}: {exc}")

    # ── 4. Relationships → edges ──────────────────────────────────────────────
    try:
        rels = await meta_store.list_relationships(
            repository_id=repository_id, limit=50000, tenant_id=tenant_id
        )
    except Exception as exc:
        logger.warning("relationship fetch failed", error=str(exc))
        rels = []

    for rel in rels:
        source_name = rel.get("source_entity", "")
        target_name = rel.get("target_entity", "")
        rel_type = rel.get("relationship_type", "RELATED")
        if not source_name or not target_name:
            continue

        # Resolve parser-provided names to real node ids. Endpoints that
        # don't resolve are references outside this repo (stdlib/third-party
        # imports, external base classes, etc.) - there's no node to point
        # to, so the edge is skipped rather than stored dangling.
        source = qname_to_id.get(source_name) or name_to_id.get(source_name)
        target = qname_to_id.get(target_name) or name_to_id.get(target_name)
        if not source or not target:
            stats.edges_unresolved += 1
            continue

        edge = GraphEdge(
            source_id=source,
            target_id=target,
            relationship=rel_type,
            repository_id=repository_id,
            branch=branch,
            confidence=float(rel.get("confidence", 1.0)),
            properties={},
        )
        try:
            await graph_store.upsert_edge(edge)
            stats.edges_upserted += 1
        except Exception as exc:
            stats.errors += 1
            stats.error_details.append(f"edge upsert {source}->{target}: {exc}")

    logger.info(
        "graph build complete",
        repository_id=repository_id,
        nodes=stats.nodes_upserted,
        edges=stats.edges_upserted,
        errors=stats.errors,
    )
    return stats
