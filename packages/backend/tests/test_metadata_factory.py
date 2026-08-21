"""Tests for the MetadataStore factory (Phase 7)."""

from __future__ import annotations

import pytest


class TestMetadataStoreFactory:
    def test_local_mode_returns_sqlite(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("RUNTIME_MODE", "local")
        from codeanalyzer.config import get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.metadata.factory import get_metadata_store
        from codeanalyzer.metadata.sqlite_store import SQLiteMetadataStore

        store = get_metadata_store()
        assert isinstance(store, SQLiteMetadataStore)
        get_settings.cache_clear()  # type: ignore[attr-defined]

    def test_auto_mode_returns_sqlite(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("RUNTIME_MODE", "auto")
        from codeanalyzer.config import get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.metadata.factory import get_metadata_store
        from codeanalyzer.metadata.sqlite_store import SQLiteMetadataStore

        store = get_metadata_store()
        assert isinstance(store, SQLiteMetadataStore)
        get_settings.cache_clear()  # type: ignore[attr-defined]

    def test_cloud_mode_returns_postgres(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("RUNTIME_MODE", "cloud")
        from codeanalyzer.config import get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.metadata.factory import get_metadata_store
        from codeanalyzer.metadata.postgres_store import PostgresMetadataStore

        store = get_metadata_store()
        assert isinstance(store, PostgresMetadataStore)
        get_settings.cache_clear()  # type: ignore[attr-defined]

    def test_hybrid_mode_returns_postgres(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("RUNTIME_MODE", "hybrid")
        from codeanalyzer.config import get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.metadata.factory import get_metadata_store
        from codeanalyzer.metadata.postgres_store import PostgresMetadataStore

        store = get_metadata_store()
        assert isinstance(store, PostgresMetadataStore)
        get_settings.cache_clear()  # type: ignore[attr-defined]

    def test_force_sqlite_overrides_mode(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("RUNTIME_MODE", "cloud")
        from codeanalyzer.config import get_settings

        get_settings.cache_clear()  # type: ignore[attr-defined]
        from codeanalyzer.metadata.factory import get_metadata_store
        from codeanalyzer.metadata.sqlite_store import SQLiteMetadataStore

        store = get_metadata_store(force_sqlite=True)
        assert isinstance(store, SQLiteMetadataStore)
        get_settings.cache_clear()  # type: ignore[attr-defined]
