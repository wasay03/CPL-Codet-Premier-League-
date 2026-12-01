"""Alembic runs once per league, each in its own schema:

    alembic -x league=cricket upgrade head     # schema public (the default)
    alembic -x league=football upgrade head    # schema football

The schema is created if needed, holds its own alembic_version table, and is the only schema on the
search path for the migration's transaction (SET LOCAL, so it is safe on a transaction pooler).
"""
import asyncio

from alembic import context
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.config import get_settings
from app.leagues import DEFAULT_LEAGUE, league_or_404
from app.models import Base

target_metadata = Base.metadata
LEAGUE = league_or_404(context.get_x_argument(as_dictionary=True).get("league", DEFAULT_LEAGUE))
SCHEMA = LEAGUE.schema


def do_run_migrations(connection) -> None:
    connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'))
    connection.commit()
    context.configure(
        connection=connection, target_metadata=target_metadata, compare_type=True, version_table_schema=SCHEMA
    )
    with context.begin_transaction():
        connection.execute(text(f'SET LOCAL search_path TO "{SCHEMA}"'))
        context.run_migrations()


async def run_async() -> None:
    s = get_settings()
    engine = create_async_engine(s.async_database_url, poolclass=NullPool, connect_args=s.db_connect_args)
    async with engine.connect() as conn:
        await conn.run_sync(do_run_migrations)
    await engine.dispose()


def run_offline() -> None:
    context.configure(url=get_settings().async_database_url, target_metadata=target_metadata, literal_binds=True,
                      version_table_schema=SCHEMA)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_offline()
else:
    asyncio.run(run_async())
