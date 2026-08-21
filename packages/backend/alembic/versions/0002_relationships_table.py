"""Add relationships table for graph edges stored in the metadata store.

Revision ID: 0002_relationships_table
Revises: 0001_initial_schema
Create Date: 2026-07-24
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_relationships_table"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "relationships",
        sa.Column("id",                sa.String(255),  primary_key=True),
        sa.Column("repository_id",     sa.String(255),  nullable=False, index=True),
        sa.Column("branch",            sa.String(255),  nullable=False, server_default="main"),
        sa.Column("commit_hash",       sa.String(64),   nullable=False, server_default=""),
        sa.Column("source_entity",     sa.String(1024), nullable=False),
        sa.Column("target_entity",     sa.String(1024), nullable=False),
        sa.Column("relationship_type", sa.String(64),   nullable=False),
        sa.Column("source_file",       sa.String(4096), nullable=True),
        sa.Column("confidence",        sa.Float,        nullable=False, server_default="1.0"),
        sa.Column("extra",             sa.Text,         nullable=True),
        sa.Column("created_at",        sa.DateTime,     nullable=False,
                  server_default=sa.text("(CURRENT_TIMESTAMP)")),
        sa.Column("updated_at",        sa.DateTime,     nullable=False,
                  server_default=sa.text("(CURRENT_TIMESTAMP)")),
    )
    op.create_index("ix_relationships_source", "relationships", ["source_entity"])
    op.create_index("ix_relationships_target", "relationships", ["target_entity"])
    op.create_index("ix_relationships_type",   "relationships", ["relationship_type"])


def downgrade() -> None:
    op.drop_table("relationships")
