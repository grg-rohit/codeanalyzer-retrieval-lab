"""Initial schema - all 30 normalized entity tables.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-07-24
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Shared column factory — keeps upgrade() concise
def _entity_cols() -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column("id",            sa.String(255),  primary_key=True),
        sa.Column("repository_id", sa.String(255),  nullable=False, index=True),
        sa.Column("branch",        sa.String(255),  nullable=False, server_default="main"),
        sa.Column("commit_hash",   sa.String(64),   nullable=False, server_default=""),
        sa.Column("content_hash",  sa.String(64),   nullable=False, server_default=""),
        sa.Column("source_file",   sa.String(4096), nullable=True),
        sa.Column("start_line",    sa.Integer,      nullable=True),
        sa.Column("end_line",      sa.Integer,      nullable=True),
        sa.Column("start_col",     sa.Integer,      nullable=True),
        sa.Column("end_col",       sa.Integer,      nullable=True),
        sa.Column("confidence",    sa.Float,        nullable=False, server_default="1.0"),
        sa.Column("extra",         sa.Text,         nullable=True),
        sa.Column("created_at",    sa.DateTime,     nullable=False, server_default=sa.text("(CURRENT_TIMESTAMP)")),
        sa.Column("updated_at",    sa.DateTime,     nullable=False, server_default=sa.text("(CURRENT_TIMESTAMP)")),
    ]


def upgrade() -> None:
    # ── repositories ─────────────────────────────────────────────────────────
    op.create_table(
        "repositories",
        *_entity_cols(),
        sa.Column("name",           sa.String(512),  nullable=False),
        sa.Column("path",           sa.String(4096), nullable=False),
        sa.Column("remote_url",     sa.String(2048), nullable=True),
        sa.Column("default_branch", sa.String(255),  server_default="main"),
        sa.Column("scanned_at",     sa.DateTime,     nullable=True),
    )

    # ── branches ──────────────────────────────────────────────────────────────
    op.create_table(
        "branches",
        *_entity_cols(),
        sa.Column("name",        sa.String(255), nullable=False),
        sa.Column("is_default",  sa.Integer,     server_default="0"),
        sa.Column("head_commit", sa.String(64),  nullable=True),
    )

    # ── commits ───────────────────────────────────────────────────────────────
    op.create_table(
        "commits",
        *_entity_cols(),
        sa.Column("sha",          sa.String(64),  nullable=False),
        sa.Column("message",      sa.Text,        nullable=True),
        sa.Column("author_name",  sa.String(512), nullable=True),
        sa.Column("author_email", sa.String(512), nullable=True),
        sa.Column("committed_at", sa.DateTime,    nullable=True),
    )
    op.create_index("ix_commits_sha", "commits", ["sha"])

    # ── pull_requests ─────────────────────────────────────────────────────────
    op.create_table(
        "pull_requests",
        *_entity_cols(),
        sa.Column("pr_number",   sa.Integer,     nullable=True),
        sa.Column("title",       sa.String(1024),nullable=True),
        sa.Column("state",       sa.String(64),  server_default="open"),
        sa.Column("base_branch", sa.String(255), nullable=True),
        sa.Column("head_branch", sa.String(255), nullable=True),
    )

    # ── directories ───────────────────────────────────────────────────────────
    op.create_table(
        "directories",
        *_entity_cols(),
        sa.Column("path",        sa.String(4096), nullable=False),
        sa.Column("parent_path", sa.String(4096), nullable=True),
    )

    # ── files ─────────────────────────────────────────────────────────────────
    op.create_table(
        "files",
        *_entity_cols(),
        sa.Column("path",       sa.String(4096), nullable=False),
        sa.Column("language",   sa.String(64),   nullable=True),
        sa.Column("size_bytes", sa.Integer,      server_default="0"),
        sa.Column("is_binary",  sa.Integer,      server_default="0"),
        sa.Column("is_secret",  sa.Integer,      server_default="0"),
    )
    op.create_index("ix_files_path", "files", ["path"])

    # ── modules ───────────────────────────────────────────────────────────────
    op.create_table(
        "modules",
        *_entity_cols(),
        sa.Column("name",           sa.String(512),  nullable=False),
        sa.Column("qualified_name", sa.String(1024), nullable=True),
    )

    # ── packages ──────────────────────────────────────────────────────────────
    op.create_table(
        "packages",
        *_entity_cols(),
        sa.Column("name",      sa.String(512), nullable=False),
        sa.Column("version",   sa.String(128), nullable=True),
        sa.Column("ecosystem", sa.String(64),  nullable=True),
    )

    # ── external_packages ────────────────────────────────────────────────────
    op.create_table(
        "external_packages",
        *_entity_cols(),
        sa.Column("name",               sa.String(512), nullable=False),
        sa.Column("version",            sa.String(128), nullable=True),
        sa.Column("ecosystem",          sa.String(64),  nullable=True),
        sa.Column("is_dev_dependency",  sa.Integer,     server_default="0"),
    )

    # ── classes ───────────────────────────────────────────────────────────────
    op.create_table(
        "classes",
        *_entity_cols(),
        sa.Column("name",           sa.String(512),  nullable=False),
        sa.Column("qualified_name", sa.String(1024), nullable=True),
        sa.Column("is_abstract",    sa.Integer,      server_default="0"),
        sa.Column("bases",          sa.Text,         nullable=True),
    )

    # ── interfaces ────────────────────────────────────────────────────────────
    op.create_table(
        "interfaces",
        *_entity_cols(),
        sa.Column("name",           sa.String(512),  nullable=False),
        sa.Column("qualified_name", sa.String(1024), nullable=True),
    )

    # ── functions ─────────────────────────────────────────────────────────────
    op.create_table(
        "functions",
        *_entity_cols(),
        sa.Column("name",           sa.String(512),  nullable=False),
        sa.Column("qualified_name", sa.String(1024), nullable=True),
        sa.Column("return_type",    sa.String(512),  nullable=True),
        sa.Column("is_async",       sa.Integer,      server_default="0"),
        sa.Column("is_generator",   sa.Integer,      server_default="0"),
        sa.Column("parameters",     sa.Text,         nullable=True),
    )

    # ── methods ───────────────────────────────────────────────────────────────
    op.create_table(
        "methods",
        *_entity_cols(),
        sa.Column("name",            sa.String(512), nullable=False),
        sa.Column("class_id",        sa.String(255), nullable=True),
        sa.Column("return_type",     sa.String(512), nullable=True),
        sa.Column("is_async",        sa.Integer,     server_default="0"),
        sa.Column("is_static",       sa.Integer,     server_default="0"),
        sa.Column("is_class_method", sa.Integer,     server_default="0"),
        sa.Column("parameters",      sa.Text,        nullable=True),
    )

    # ── variables ─────────────────────────────────────────────────────────────
    op.create_table(
        "variables",
        *_entity_cols(),
        sa.Column("name",            sa.String(512), nullable=False),
        sa.Column("type_annotation", sa.String(512), nullable=True),
        sa.Column("scope",           sa.String(64),  server_default="module"),
    )

    # ── components ────────────────────────────────────────────────────────────
    op.create_table(
        "components",
        *_entity_cols(),
        sa.Column("name",      sa.String(512), nullable=False),
        sa.Column("framework", sa.String(64),  nullable=True),
        sa.Column("is_client", sa.Integer,     server_default="0"),
    )

    # ── hooks ─────────────────────────────────────────────────────────────────
    op.create_table(
        "hooks",
        *_entity_cols(),
        sa.Column("name",      sa.String(512), nullable=False),
        sa.Column("is_custom", sa.Integer,     server_default="1"),
    )

    # ── endpoints ─────────────────────────────────────────────────────────────
    op.create_table(
        "endpoints",
        *_entity_cols(),
        sa.Column("path",         sa.String(2048), nullable=False),
        sa.Column("method",       sa.String(16),   server_default="GET"),
        sa.Column("handler_name", sa.String(512),  nullable=True),
    )

    # ── controllers ───────────────────────────────────────────────────────────
    op.create_table(
        "controllers",
        *_entity_cols(),
        sa.Column("name",      sa.String(512),  nullable=False),
        sa.Column("base_path", sa.String(2048), nullable=True),
    )

    # ── services ──────────────────────────────────────────────────────────────
    op.create_table(
        "services",
        *_entity_cols(),
        sa.Column("name",         sa.String(512), nullable=False),
        sa.Column("service_type", sa.String(64),  nullable=True),
    )

    # ── events ────────────────────────────────────────────────────────────────
    op.create_table(
        "events",
        *_entity_cols(),
        sa.Column("name",           sa.String(512), nullable=False),
        sa.Column("payload_schema", sa.Text,        nullable=True),
    )

    # ── queues ────────────────────────────────────────────────────────────────
    op.create_table(
        "queues",
        *_entity_cols(),
        sa.Column("name",       sa.String(512), nullable=False),
        sa.Column("queue_type", sa.String(64),  nullable=True),
    )

    # ── models (ORM models) ───────────────────────────────────────────────────
    op.create_table(
        "models",
        *_entity_cols(),
        sa.Column("name",     sa.String(512), nullable=False),
        sa.Column("orm_type", sa.String(64),  nullable=True),
    )

    # ── db_tables ─────────────────────────────────────────────────────────────
    op.create_table(
        "db_tables",
        *_entity_cols(),
        sa.Column("name",        sa.String(512), nullable=False),
        sa.Column("schema_name", sa.String(255), nullable=True),
    )

    # ── db_columns ────────────────────────────────────────────────────────────
    op.create_table(
        "db_columns",
        *_entity_cols(),
        sa.Column("name",           sa.String(512), nullable=False),
        sa.Column("table_id",       sa.String(255), nullable=True),
        sa.Column("data_type",      sa.String(128), nullable=True),
        sa.Column("is_nullable",    sa.Integer,     server_default="1"),
        sa.Column("is_primary_key", sa.Integer,     server_default="0"),
    )

    # ── migrations ────────────────────────────────────────────────────────────
    op.create_table(
        "migrations",
        *_entity_cols(),
        sa.Column("name",       sa.String(512), nullable=False),
        sa.Column("revision",   sa.String(64),  nullable=True),
        sa.Column("applied_at", sa.DateTime,    nullable=True),
    )

    # ── serializers ───────────────────────────────────────────────────────────
    op.create_table(
        "serializers",
        *_entity_cols(),
        sa.Column("name", sa.String(512), nullable=False),
    )

    # ── schemas ───────────────────────────────────────────────────────────────
    op.create_table(
        "schemas",
        *_entity_cols(),
        sa.Column("name",        sa.String(512), nullable=False),
        sa.Column("schema_type", sa.String(64),  nullable=True),
    )

    # ── configurations ────────────────────────────────────────────────────────
    op.create_table(
        "configurations",
        *_entity_cols(),
        sa.Column("key",         sa.String(512),  nullable=False),
        sa.Column("value",       sa.Text,         nullable=True),
        sa.Column("config_file", sa.String(4096), nullable=True),
    )

    # ── environment_variables ─────────────────────────────────────────────────
    op.create_table(
        "environment_variables",
        *_entity_cols(),
        sa.Column("key",           sa.String(512), nullable=False),
        sa.Column("default_value", sa.Text,        nullable=True),
        sa.Column("is_secret",     sa.Integer,     server_default="0"),
    )

    # ── tests ─────────────────────────────────────────────────────────────────
    op.create_table(
        "tests",
        *_entity_cols(),
        sa.Column("name",      sa.String(512), nullable=False),
        sa.Column("test_type", sa.String(64),  nullable=True),
        sa.Column("status",    sa.String(32),  server_default="unknown"),
    )


def downgrade() -> None:
    tables = [
        "tests", "environment_variables", "configurations", "schemas",
        "serializers", "migrations", "db_columns", "db_tables", "models",
        "queues", "events", "services", "controllers", "endpoints",
        "hooks", "components", "variables", "methods", "functions",
        "interfaces", "classes", "external_packages", "packages",
        "modules", "files", "directories", "pull_requests", "commits",
        "branches", "repositories",
    ]
    for t in tables:
        op.drop_table(t)
