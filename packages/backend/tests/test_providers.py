"""Tests that all eight provider ABCs are importable and structurally correct.

These are pure import / interface tests — no concrete implementations needed.
"""

from __future__ import annotations

import inspect

import pytest


class TestProviderImports:
    """Verify all eight provider classes can be imported from the package."""

    def test_import_all_providers(self) -> None:
        from codeanalyzer.providers import (
            EmbeddingProvider,
            FileStorageProvider,
            GraphStore,
            LLMProvider,
            MetadataStore,
            QueueProvider,
            RuntimeHealthProvider,
            VectorStore,
        )

        providers = [
            LLMProvider,
            EmbeddingProvider,
            GraphStore,
            VectorStore,
            MetadataStore,
            QueueProvider,
            FileStorageProvider,
            RuntimeHealthProvider,
        ]
        assert len(providers) == 8

    def test_all_are_abstract(self) -> None:
        from codeanalyzer.providers import (
            EmbeddingProvider,
            FileStorageProvider,
            GraphStore,
            LLMProvider,
            MetadataStore,
            QueueProvider,
            RuntimeHealthProvider,
            VectorStore,
        )

        for cls in (
            LLMProvider,
            EmbeddingProvider,
            GraphStore,
            VectorStore,
            MetadataStore,
            QueueProvider,
            FileStorageProvider,
            RuntimeHealthProvider,
        ):
            assert inspect.isabstract(cls), f"{cls.__name__} should be abstract"

    def test_cannot_instantiate_abstract_providers(self) -> None:
        from codeanalyzer.providers import LLMProvider

        with pytest.raises(TypeError):
            LLMProvider()  # type: ignore[abstract]


class TestLLMProviderInterface:
    def test_has_required_methods(self) -> None:
        from codeanalyzer.providers.llm import LLMProvider

        for method in ("complete", "chat", "stream", "is_available"):
            assert hasattr(LLMProvider, method), f"LLMProvider missing method: {method}"

    def test_message_valid_roles(self) -> None:
        from codeanalyzer.providers.llm import Message

        m = Message(role="user", content="hello")
        assert m.to_dict() == {"role": "user", "content": "hello"}

    def test_message_invalid_role(self) -> None:
        from codeanalyzer.providers.llm import Message

        with pytest.raises(ValueError):
            Message(role="invalid", content="oops")


class TestEmbeddingProviderInterface:
    def test_has_required_methods(self) -> None:
        from codeanalyzer.providers.embedding import EmbeddingProvider

        for method in ("embed_text", "embed_batch", "is_available"):
            assert hasattr(EmbeddingProvider, method)

    def test_dimension_is_abstract_property(self) -> None:
        from codeanalyzer.providers.embedding import EmbeddingProvider

        assert "dimension" in {m for m in EmbeddingProvider.__abstractmethods__}


class TestGraphStoreInterface:
    def test_has_required_methods(self) -> None:
        from codeanalyzer.providers.graph_store import GraphStore

        required = {
            "upsert_node",
            "upsert_edge",
            "delete_node",
            "delete_repository",
            "get_node",
            "get_neighbours",
            "find_path",
            "list_nodes",
            "node_count",
            "is_available",
        }
        for method in required:
            assert hasattr(GraphStore, method), f"GraphStore missing: {method}"

    def test_graph_node_defaults(self) -> None:
        from codeanalyzer.providers.graph_store import GraphNode

        node = GraphNode(id="n1", entity_type="Function")
        assert node.confidence == 1.0
        assert node.properties == {}

    def test_graph_edge_defaults(self) -> None:
        from codeanalyzer.providers.graph_store import GraphEdge

        edge = GraphEdge(source_id="a", target_id="b", relationship="CALLS")
        assert edge.confidence == 1.0


class TestVectorStoreInterface:
    def test_has_required_methods(self) -> None:
        from codeanalyzer.providers.vector_store import VectorStore

        for method in (
            "ensure_collection",
            "delete_collection",
            "upsert",
            "delete",
            "search",
            "count",
            "is_available",
        ):
            assert hasattr(VectorStore, method)

    def test_search_result_defaults(self) -> None:
        from codeanalyzer.providers.vector_store import SearchResult

        r = SearchResult(id="x", score=0.9)
        assert r.payload == {}


class TestMetadataStoreInterface:
    def test_has_required_methods(self) -> None:
        from codeanalyzer.providers.metadata_store import MetadataStore

        for method in (
            "initialize",
            "close",
            "upsert_entity",
            "get_entity",
            "list_entities",
            "delete_entity",
            "delete_repository",
            "get_content_hash",
            "is_available",
        ):
            assert hasattr(MetadataStore, method)


class TestQueueProviderInterface:
    def test_has_required_methods(self) -> None:
        from codeanalyzer.providers.queue import QueueProvider

        for method in ("enqueue", "dequeue", "ack", "nack", "get_status", "is_available"):
            assert hasattr(QueueProvider, method)

    def test_task_defaults(self) -> None:
        from codeanalyzer.providers.queue import Task

        t = Task(id="t1", task_type="scan")
        assert t.retry_count == 0
        assert t.max_retries == 3
        assert t.priority == 0


class TestFileStorageProviderInterface:
    def test_has_required_methods(self) -> None:
        from codeanalyzer.providers.file_storage import FileStorageProvider

        for method in ("write", "read", "delete", "exists", "list_keys", "is_available"):
            assert hasattr(FileStorageProvider, method)


class TestRuntimeHealthProviderInterface:
    def test_has_required_methods(self) -> None:
        from codeanalyzer.providers.runtime_health import RuntimeHealthProvider

        for method in ("check", "check_service"):
            assert hasattr(RuntimeHealthProvider, method)

    def test_service_status_enum_values(self) -> None:
        from codeanalyzer.providers.runtime_health import ServiceStatus

        assert ServiceStatus.OK.value == "ok"
        assert ServiceStatus.DEGRADED.value == "degraded"
        assert ServiceStatus.UNAVAILABLE.value == "unavailable"

    def test_service_health_defaults(self) -> None:
        from codeanalyzer.providers.runtime_health import ServiceHealth, ServiceStatus

        sh = ServiceHealth(name="redis", status=ServiceStatus.OK)
        assert sh.latency_ms is None
        assert sh.detail == ""
