"""Add tenant_id to every entity table + relationships, add tenants/users.

Phase 7 — PostgreSQL cloud metadata store, tenant scoping, and JWT auth.

On PostgreSQL, also enables Row-Level Security on every tenant-scoped table
as defense-in-depth: even a query that forgets to filter by tenant_id
cannot see rows belonging to another tenant, as long as the session sets
``app.tenant_id`` (see metadata/postgres_store.py::_set_tenant_context).
SQLite has no RLS equivalent, so this step is skipped on that dialect.

Revision ID: 0003_tenant_and_users
Revises: 0002_relationships_table
Create Date: 2026-08-16
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_tenant_and_users"
down_revision: Union[str, None] = "0002_relationships_table"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Every table that carries EntityMixin, plus relationships (added separately
# in 0002 so it isn't part of the entity-table set from 0001).
_ENTITY_TABLES = [
    "repositories", "branches", "commits", "pull_requests",
    "directories", "files", "modules", "packages", "external_packages",
    "classes", "interfaces", "functions", "methods", "variables",
    "components", "hooks", "endpoints", "controllers", "services",
    "events", "queues", "models", "db_tables", "db_columns", "migrations",
    "serializers", "schemas", "configurations", "environment_variables", "tests",
]
_ALL_TENANT_TABLES = [*_ENTITY_TABLES, "relationships"]


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    for table in _ALL_TENANT_TABLES:
        with op.batch_alter_table(table) as batch_op:
            batch_op.add_column(
                sa.Column("tenant_id", sa.String(255), nullable=False, server_default="local")
            )
            batch_op.create_index(f"ix_{table}_tenant_id", ["tenant_id"])

    op.create_table(
        "tenants",
        sa.Column("id", sa.String(255), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column(
            "created_at", sa.DateTime, nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
        ),
    )
    op.create_index("ix_tenants_name", "tenants", ["name"], unique=True)

    op.create_table(
        "users",
        sa.Column("id", sa.String(255), primary_key=True),
        sa.Column("tenant_id", sa.String(255), nullable=False),
        sa.Column("username", sa.String(255), nullable=False),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column(
            "created_at", sa.DateTime, nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
        ),
    )
    op.create_index("ix_users_tenant_id", "users", ["tenant_id"])
    op.create_index("ix_users_username", "users", ["username"])

    if is_postgres:
        for table in _ALL_TENANT_TABLES:
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(
                f"CREATE POLICY tenant_isolation ON {table} "
                f"USING (tenant_id = current_setting('app.tenant_id', true))"
            )


def downgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    if is_postgres:
        for table in _ALL_TENANT_TABLES:
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
            op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")

    op.drop_index("ix_users_username", table_name="users")
    op.drop_index("ix_users_tenant_id", table_name="users")
    op.drop_table("users")

    op.drop_index("ix_tenants_name", table_name="tenants")
    op.drop_table("tenants")

    for table in _ALL_TENANT_TABLES:
        with op.batch_alter_table(table) as batch_op:
            batch_op.drop_index(f"ix_{table}_tenant_id")
            batch_op.drop_column("tenant_id")
