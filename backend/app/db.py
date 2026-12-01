from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from .config import get_settings
from .leagues import DEFAULT_LEAGUE, LEAGUES, League, current_league

_settings = get_settings()

engine = create_async_engine(
    _settings.async_database_url,
    pool_pre_ping=True,
    connect_args=_settings.db_connect_args,
    **({"poolclass": NullPool} if _settings.use_nullpool else {"pool_size": 10, "max_overflow": 5}),
)

# One session factory per league. The schema translate map writes the league's schema into every
# statement (football.players), which is safe on Supabase's transaction pooler. `SET search_path`
# is not: pgbouncer hands server connections to other clients between transactions.
_makers: dict[str, async_sessionmaker[AsyncSession]] = {
    key: async_sessionmaker(
        engine.execution_options(schema_translate_map={None: league.schema}), expire_on_commit=False
    )
    for key, league in LEAGUES.items()
}


def sessionmaker_for(league: str | League) -> async_sessionmaker[AsyncSession]:
    return _makers[league if isinstance(league, str) else league.key]


# The cricket league's sessions (schema `public`), for scripts and older call sites.
SessionLocal = sessionmaker_for(DEFAULT_LEAGUE)


async def get_session(league: Annotated[League, Depends(current_league)]) -> AsyncIterator[AsyncSession]:
    async with sessionmaker_for(league)() as session:
        yield session


async def release_connection(session: AsyncSession) -> None:
    """End the session's read-only transaction so its pooled connection goes back to the pool.

    A request that waits on the auction engine's lock must not sit on a connection the lock holder
    needs, or a busy room exhausts the pool ("QueuePool limit reached"). With NullPool (serverless)
    there is no pool to exhaust, and releasing would just close the connection and force a reconnect
    on the next query, so it is skipped there.
    """
    bind = session.bind
    if bind is not None and not isinstance(bind.pool, NullPool):
        await session.commit()
