"""Alembic migration environment.

Supports both offline (generate SQL) and online (apply directly) modes.
The database URL is always sourced from application settings so it stays
in sync with docker-compose environment variables.
"""

from __future__ import annotations

import asyncio
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

# Load application settings early so the URL is available
from codeanalyzer.config import get_settings
from codeanalyzer.db.base import Base

# Import ALL models so their metadata is registered with Base
import codeanalyzer.db.models  # noqa: F401

# Alembic Config object
config = context.config

# ALEMBIC_DB=postgres targets settings.database_url instead of SQLite — this
# is what "a separate migration environment" for PostgreSQL means in
# practice here: one env.py, two target URLs, selected explicitly rather
# than inferred from RUNTIME_MODE (migrations should never run implicitly).
settings = get_settings()
_target_postgres = os.environ.get("ALEMBIC_DB", "sqlite").lower() == "postgres"
if _target_postgres:
    config.set_main_option("sqlalchemy.url", settings.database_url)
else:
    db_path = settings.sqlite_path
    config.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations without a live DB connection (generates SQL)."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,  # required for SQLite ALTER TABLE support
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
