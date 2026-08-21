"""Shared entity_type -> ORM model mapping used by every MetadataStore backend.

Kept in one place so SQLiteMetadataStore and PostgresMetadataStore cannot
drift out of sync with each other or with db/models.py.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from codeanalyzer.db.base import Base
from codeanalyzer.db.models import (
    BranchModel,
    ClassModel,
    ColumnModel,
    CommitModel,
    ComponentModel,
    ConfigurationModel,
    ControllerModel,
    DirectoryModel,
    EndpointModel,
    EnvironmentVariableModel,
    EventModel,
    ExternalPackageModel,
    FileModel,
    FunctionModel,
    HookModel,
    InterfaceModel,
    MethodModel,
    MigrationModel,
    ModelEntityModel,
    ModuleModel,
    PackageModel,
    PullRequestModel,
    QueueModel,
    RelationshipModel,
    RepositoryModel,
    SchemaModel,
    SerializerModel,
    ServiceModel,
    TableModel,
    TestModel,
    VariableModel,
)

MODEL_MAP: dict[str, type[Base]] = {
    "repository": RepositoryModel,
    "branch": BranchModel,
    "commit": CommitModel,
    "pull_request": PullRequestModel,
    "directory": DirectoryModel,
    "file": FileModel,
    "module": ModuleModel,
    "package": PackageModel,
    "external_package": ExternalPackageModel,
    "class": ClassModel,
    "interface": InterfaceModel,
    "function": FunctionModel,
    "method": MethodModel,
    "variable": VariableModel,
    "component": ComponentModel,
    "hook": HookModel,
    "endpoint": EndpointModel,
    "controller": ControllerModel,
    "service": ServiceModel,
    "event": EventModel,
    "queue": QueueModel,
    "relationship": RelationshipModel,
    "model": ModelEntityModel,
    "table": TableModel,
    "column": ColumnModel,
    "migration": MigrationModel,
    "serializer": SerializerModel,
    "schema": SchemaModel,
    "configuration": ConfigurationModel,
    "environment_variable": EnvironmentVariableModel,
    "test": TestModel,
}


def model_for(entity_type: str) -> type[Base]:
    model = MODEL_MAP.get(entity_type)
    if model is None:
        raise ValueError(f"Unknown entity_type: {entity_type!r}. Valid: {sorted(MODEL_MAP)}")
    return model


def row_to_dict(row: Base) -> dict[str, Any]:
    """Convert a SQLAlchemy ORM row to a plain dict."""
    d: dict[str, Any] = {}
    for col in row.__table__.columns:
        val = getattr(row, col.name)
        if isinstance(val, datetime):
            val = val.isoformat()
        d[col.name] = val
    return d
