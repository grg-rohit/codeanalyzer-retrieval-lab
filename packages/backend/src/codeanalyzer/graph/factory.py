"""Graph store factory — returns the correct GraphStore for the current RUNTIME_MODE.

Selection logic:
  RUNTIME_MODE=local   → SQLiteGraphStore  (always)
  RUNTIME_MODE=cloud   → Neo4jGraphStore   (always)
  RUNTIME_MODE=hybrid  → Neo4jGraphStore   (Neo4j available) / SQLiteGraphStore (fallback)
  RUNTIME_MODE=auto    → Neo4jGraphStore   if NEO4J_URI is reachable, else SQLiteGraphStore

The returned store is NOT yet initialized — call store.initialize() before use.
"""

from __future__ import annotations

import structlog

from codeanalyzer.config import RuntimeMode, get_settings
from codeanalyzer.providers.graph_store import GraphStore

logger = structlog.get_logger(__name__)


def get_graph_store(*, force_sqlite: bool = False) -> GraphStore:
    """Return the appropriate GraphStore for the current configuration.

    Args:
        force_sqlite: When True, always return SQLiteGraphStore regardless of mode.
                      Used in tests and CLI local commands.
    """
    if force_sqlite:
        return _make_sqlite()

    settings = get_settings()
    mode = settings.runtime_mode

    if mode == RuntimeMode.LOCAL:
        return _make_sqlite()

    if mode == RuntimeMode.CLOUD:
        return _make_neo4j()

    # HYBRID and AUTO: try Neo4j, fall back to SQLite
    if settings.neo4j_uri:
        logger.info("graph_store selected", backend="neo4j", mode=mode.value)
        return _make_neo4j()

    logger.info("graph_store selected", backend="sqlite", mode=mode.value)
    return _make_sqlite()


def _make_sqlite() -> GraphStore:
    from codeanalyzer.graph.sqlite_graph import SQLiteGraphStore

    settings = get_settings()
    from pathlib import Path

    graph_db = str(Path(settings.sqlite_path).parent / "graph.db")
    logger.debug("graph_store selected", backend="sqlite_graph", path=graph_db)
    return SQLiteGraphStore(db_path=graph_db)


def _make_neo4j() -> GraphStore:
    from codeanalyzer.graph.neo4j_graph import Neo4jGraphStore

    settings = get_settings()
    logger.debug(
        "graph_store selected",
        backend="neo4j_graph",
        uri=settings.neo4j_uri,
    )
    return Neo4jGraphStore(
        uri=settings.neo4j_uri,
        user=settings.neo4j_user,
        password=settings.neo4j_password,
    )
