"""SQLAlchemy ORM models — all 30 normalized code entities.

Every model carries the standard audit columns:
  id, repository_id, branch, commit_hash, content_hash,
  source_file, start_line, end_line, start_col, end_col,
  confidence, created_at, updated_at.

Models are intentionally kept flat (no FK constraints between entities)
because relationships are stored in the graph store, not the RDBMS.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from codeanalyzer.db.base import Base

# ── Shared mixin ──────────────────────────────────────────────────────────────


class EntityMixin:
    """Columns shared by every normalized entity."""

    id: Mapped[str] = mapped_column(String(255), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(255), default="local", nullable=False, index=True)
    repository_id: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    branch: Mapped[str] = mapped_column(String(255), default="main", nullable=False)
    commit_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    source_file: Mapped[str | None] = mapped_column(String(4096), nullable=True)
    start_line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    start_col: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_col: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    extra: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON blob for extra props
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


# ── Core VCS entities ─────────────────────────────────────────────────────────


class RepositoryModel(EntityMixin, Base):
    __tablename__ = "repositories"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    path: Mapped[str] = mapped_column(String(4096), nullable=False)
    remote_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    default_branch: Mapped[str] = mapped_column(String(255), default="main")
    scanned_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class BranchModel(EntityMixin, Base):
    __tablename__ = "branches"
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    is_default: Mapped[int] = mapped_column(Integer, default=0)
    head_commit: Mapped[str | None] = mapped_column(String(64), nullable=True)


class CommitModel(EntityMixin, Base):
    __tablename__ = "commits"
    sha: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    author_name: Mapped[str | None] = mapped_column(String(512), nullable=True)
    author_email: Mapped[str | None] = mapped_column(String(512), nullable=True)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class PullRequestModel(EntityMixin, Base):
    __tablename__ = "pull_requests"
    pr_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    title: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    state: Mapped[str] = mapped_column(String(64), default="open")
    base_branch: Mapped[str | None] = mapped_column(String(255), nullable=True)
    head_branch: Mapped[str | None] = mapped_column(String(255), nullable=True)


# ── File-system entities ──────────────────────────────────────────────────────


class DirectoryModel(EntityMixin, Base):
    __tablename__ = "directories"
    path: Mapped[str] = mapped_column(String(4096), nullable=False)
    parent_path: Mapped[str | None] = mapped_column(String(4096), nullable=True)


class FileModel(EntityMixin, Base):
    __tablename__ = "files"
    path: Mapped[str] = mapped_column(String(4096), nullable=False, index=True)
    language: Mapped[str | None] = mapped_column(String(64), nullable=True)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    is_binary: Mapped[int] = mapped_column(Integer, default=0)
    is_secret: Mapped[int] = mapped_column(Integer, default=0)


class ModuleModel(EntityMixin, Base):
    __tablename__ = "modules"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    qualified_name: Mapped[str | None] = mapped_column(String(1024), nullable=True)


class PackageModel(EntityMixin, Base):
    __tablename__ = "packages"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    ecosystem: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ExternalPackageModel(EntityMixin, Base):
    __tablename__ = "external_packages"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    ecosystem: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_dev_dependency: Mapped[int] = mapped_column(Integer, default=0)


# ── Code structure entities ───────────────────────────────────────────────────


class ClassModel(EntityMixin, Base):
    __tablename__ = "classes"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    qualified_name: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    is_abstract: Mapped[int] = mapped_column(Integer, default=0)
    bases: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list


class InterfaceModel(EntityMixin, Base):
    __tablename__ = "interfaces"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    qualified_name: Mapped[str | None] = mapped_column(String(1024), nullable=True)


class FunctionModel(EntityMixin, Base):
    __tablename__ = "functions"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    qualified_name: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    return_type: Mapped[str | None] = mapped_column(String(512), nullable=True)
    is_async: Mapped[int] = mapped_column(Integer, default=0)
    is_generator: Mapped[int] = mapped_column(Integer, default=0)
    parameters: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list


class MethodModel(EntityMixin, Base):
    __tablename__ = "methods"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    class_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    return_type: Mapped[str | None] = mapped_column(String(512), nullable=True)
    is_async: Mapped[int] = mapped_column(Integer, default=0)
    is_static: Mapped[int] = mapped_column(Integer, default=0)
    is_class_method: Mapped[int] = mapped_column(Integer, default=0)
    parameters: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list


class VariableModel(EntityMixin, Base):
    __tablename__ = "variables"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    type_annotation: Mapped[str | None] = mapped_column(String(512), nullable=True)
    scope: Mapped[str] = mapped_column(String(64), default="module")  # module|class|function


# ── Frontend / framework entities ─────────────────────────────────────────────


class ComponentModel(EntityMixin, Base):
    __tablename__ = "components"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    framework: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_client: Mapped[int] = mapped_column(Integer, default=0)


class HookModel(EntityMixin, Base):
    __tablename__ = "hooks"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    is_custom: Mapped[int] = mapped_column(Integer, default=1)


# ── API / service entities ────────────────────────────────────────────────────


class EndpointModel(EntityMixin, Base):
    __tablename__ = "endpoints"
    path: Mapped[str] = mapped_column(String(2048), nullable=False)
    method: Mapped[str] = mapped_column(String(16), default="GET")
    handler_name: Mapped[str | None] = mapped_column(String(512), nullable=True)


class ControllerModel(EntityMixin, Base):
    __tablename__ = "controllers"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    base_path: Mapped[str | None] = mapped_column(String(2048), nullable=True)


class ServiceModel(EntityMixin, Base):
    __tablename__ = "services"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    service_type: Mapped[str | None] = mapped_column(String(64), nullable=True)


# ── Event / queue entities ────────────────────────────────────────────────────


class EventModel(EntityMixin, Base):
    __tablename__ = "events"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    payload_schema: Mapped[str | None] = mapped_column(Text, nullable=True)


class QueueModel(EntityMixin, Base):
    __tablename__ = "queues"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    queue_type: Mapped[str | None] = mapped_column(String(64), nullable=True)


# ── Data / persistence entities ───────────────────────────────────────────────


class ModelEntityModel(EntityMixin, Base):  # "Model" clashes with Pydantic; suffixed
    __tablename__ = "models"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    orm_type: Mapped[str | None] = mapped_column(String(64), nullable=True)


class TableModel(EntityMixin, Base):
    __tablename__ = "db_tables"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    schema_name: Mapped[str | None] = mapped_column(String(255), nullable=True)


class ColumnModel(EntityMixin, Base):
    __tablename__ = "db_columns"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    table_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    data_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    is_nullable: Mapped[int] = mapped_column(Integer, default=1)
    is_primary_key: Mapped[int] = mapped_column(Integer, default=0)


class MigrationModel(EntityMixin, Base):
    __tablename__ = "migrations"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    revision: Mapped[str | None] = mapped_column(String(64), nullable=True)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


# ── Schema / serializer / config entities ────────────────────────────────────


class SerializerModel(EntityMixin, Base):
    __tablename__ = "serializers"
    name: Mapped[str] = mapped_column(String(512), nullable=False)


class SchemaModel(EntityMixin, Base):
    __tablename__ = "schemas"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    schema_type: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ConfigurationModel(EntityMixin, Base):
    __tablename__ = "configurations"
    key: Mapped[str] = mapped_column(String(512), nullable=False)
    value: Mapped[str | None] = mapped_column(Text, nullable=True)
    config_file: Mapped[str | None] = mapped_column(String(4096), nullable=True)


class EnvironmentVariableModel(EntityMixin, Base):
    __tablename__ = "environment_variables"
    key: Mapped[str] = mapped_column(String(512), nullable=False)
    default_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_secret: Mapped[int] = mapped_column(Integer, default=0)


# ── Test entity ───────────────────────────────────────────────────────────────


class TestModel(EntityMixin, Base):
    __tablename__ = "tests"
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    test_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="unknown")


# ── Auth / multi-tenancy entities (Phase 7) ───────────────────────────────────
#
# These are system tables, not normalized code entities — they intentionally
# do NOT use EntityMixin (no repository_id/source_file/etc. makes sense here).


class TenantModel(Base):
    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(String(255), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )


class UserModel(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(255), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    username: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )


# ── Helper used by session.py ─────────────────────────────────────────────────


def _import_all_models() -> None:
    """No-op — importing this module registers all models with Base.metadata."""


# ── Relationships (structural edges stored in metadata store) ─────────────────


class RelationshipModel(Base):
    __tablename__ = "relationships"

    id: Mapped[str] = mapped_column(String(255), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(255), default="local", nullable=False, index=True)
    repository_id: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    branch: Mapped[str] = mapped_column(String(255), default="main", nullable=False)
    commit_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    source_entity: Mapped[str] = mapped_column(String(1024), index=True, nullable=False)
    target_entity: Mapped[str] = mapped_column(String(1024), index=True, nullable=False)
    relationship_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    source_file: Mapped[str | None] = mapped_column(String(4096), nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    extra: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )
