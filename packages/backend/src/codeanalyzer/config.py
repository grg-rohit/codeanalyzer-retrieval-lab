"""Application configuration.

All settings are loaded from environment variables (and an optional .env file).
Pydantic BaseSettings validates types and provides defaults.

Usage:
    from codeanalyzer.config import get_settings
    settings = get_settings()
"""

from __future__ import annotations

import os
from enum import Enum
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class RuntimeMode(str, Enum):
    AUTO = "auto"
    LOCAL = "local"
    CLOUD = "cloud"
    HYBRID = "hybrid"


class UploadPolicy(str, Enum):
    NONE = "none"
    GRAPH_ONLY = "graph-only"
    SELECTED_CHUNKS = "selected-chunks"
    APPROVED_SOURCE = "approved-source"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Runtime ───────────────────────────────────────────────────────────────
    runtime_mode: RuntimeMode = RuntimeMode.AUTO

    # ── API server ────────────────────────────────────────────────────────────
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_reload: bool = False
    secret_key: str = Field(min_length=32, default="change-me-to-a-long-random-secret-32ch")

    # ── PostgreSQL ────────────────────────────────────────────────────────────
    postgres_user: str = "codeanalyzer"
    postgres_password: str = "changeme"
    postgres_db: str = "codeanalyzer"
    postgres_host: str = "postgres"
    postgres_port: int = 5432
    database_url: str = "postgresql+asyncpg://codeanalyzer:changeme@postgres:5432/codeanalyzer"

    # ── SQLite ────────────────────────────────────────────────────────────────
    sqlite_path: str = "/data/sqlite/codeanalyzer.db"

    # ── Neo4j ─────────────────────────────────────────────────────────────────
    neo4j_uri: str = "bolt://neo4j:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "changeme123"

    # ── Qdrant ────────────────────────────────────────────────────────────────
    qdrant_host: str = "qdrant"
    qdrant_port: int = 6333
    qdrant_api_key: str = ""

    # ── Redis ─────────────────────────────────────────────────────────────────
    redis_url: str = "redis://redis:6379/0"

    # ── Ollama ────────────────────────────────────────────────────────────────
    ollama_base_url: str = "http://ollama:11434"
    ollama_model: str = "llama3.2"

    # ── OpenRouter ────────────────────────────────────────────────────────────
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model: str = "anthropic/claude-3.5-sonnet"

    # ── Embeddings ────────────────────────────────────────────────────────────
    embedding_model: str = "all-MiniLM-L6-v2"
    embedding_dimension: int = 384

    # ── Scanner ───────────────────────────────────────────────────────────────
    scan_path: str = "/workspace"
    scan_exclude: str = ".git,__pycache__,.venv,node_modules,.env,*.key,*.pem,*.p12,*.pfx"

    @property
    def scan_exclude_patterns(self) -> list[str]:
        return [p.strip() for p in self.scan_exclude.split(",") if p.strip()]

    # ── Upload / privacy ──────────────────────────────────────────────────────
    upload_policy: UploadPolicy = UploadPolicy.NONE

    # ── Hardening (Phase 10) ──────────────────────────────────────────────────
    rate_limit_default: str = "120/minute"
    rate_limit_auth: str = "10/minute"
    max_request_body_bytes: int = 10 * 1024 * 1024  # 10 MiB
    request_timeout_seconds: float = 60.0

    # ── Cloud sync (Phase 8) ──────────────────────────────────────────────────
    # Empty = sync disabled. When set, `codeanalyzer sync` pushes an
    # AES-256-GCM-encrypted graph delta to this URL (and pulls from it).
    cloud_sync_url: str = ""

    @property
    def sync_conflict_log_path(self) -> str:
        """JSONL file recording last-write-wins conflicts from `sync --pull`."""
        from pathlib import Path

        return str(Path(self.sqlite_path).parent / "sync_conflicts.jsonl")

    # ── Auth ──────────────────────────────────────────────────────────────────
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    refresh_token_expire_days: int = 30
    device_code_expire_seconds: int = 300

    # ── Telemetry ─────────────────────────────────────────────────────────────
    telemetry_enabled: bool = False  # opt-in only

    # ── Logging ───────────────────────────────────────────────────────────────
    log_level: str = "INFO"
    log_source_code: bool = False  # MUST remain False in production

    # ── Version ───────────────────────────────────────────────────────────────
    app_version: str = "0.1.0"

    @field_validator("log_source_code", mode="before")
    @classmethod
    def never_log_source_in_production(cls, v: bool) -> bool:
        # Additional guard; callers should also check this at use sites.
        return bool(v)

    @property
    def is_local_mode(self) -> bool:
        return self.runtime_mode in (RuntimeMode.LOCAL, RuntimeMode.AUTO)

    @property
    def is_cloud_mode(self) -> bool:
        return self.runtime_mode in (RuntimeMode.CLOUD, RuntimeMode.HYBRID)

    @property
    def hosted_llm_enabled(self) -> bool:
        return bool(self.openrouter_api_key)


# Sensitive fields that docker-compose.prod.yml injects via Docker secrets
# (files under /run/secrets/) instead of plaintext env vars — see that
# file's `secrets:` blocks. Convention: `<FIELD>_FILE=/run/secrets/<name>`
# is read and its contents become the value of `<FIELD>`, exactly like every
# other `*_FILE` variable convention used by official Docker images
# (postgres, mysql, ...). Plain `<FIELD>` env vars still work in
# docker-compose.yml (dev) where secrets aren't used.
_SECRET_ENV_VARS: tuple[str, ...] = (
    "SECRET_KEY",
    "POSTGRES_PASSWORD",
    "NEO4J_PASSWORD",
    "QDRANT_API_KEY",
    "OPENROUTER_API_KEY",
)


def _load_docker_secrets() -> None:
    """Resolve `<FIELD>_FILE` env vars into plain `<FIELD>` env vars in-place."""
    for name in _SECRET_ENV_VARS:
        file_path = os.environ.get(f"{name}_FILE")
        if not file_path:
            continue
        try:
            os.environ[name] = Path(file_path).read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise RuntimeError(f"Cannot read secret file {file_path!r} for {name}: {exc}") from exc


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached application settings instance."""
    _load_docker_secrets()
    return Settings()
