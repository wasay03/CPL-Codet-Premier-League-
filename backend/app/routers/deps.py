from typing import Annotated

from fastapi import Depends, FastAPI, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import get_session, sessionmaker_for
from ..engine.auction import AuctionEngine
from ..leagues import League, current_league
from ..ws.manager import ConnectionManager


def engine_for(app: FastAPI, league: str | League) -> AuctionEngine:
    """A league's auction engine (own lock, lot timers and sockets), created on first use.

    Created lazily so serverless hosts that skip the lifespan hook still get one.
    """
    key = league if isinstance(league, str) else league.key
    engines = getattr(app.state, "engines", None)
    if engines is None:
        engines = app.state.engines = {}
    engine = engines.get(key)
    if engine is None:
        engine = AuctionEngine(sessionmaker_for(key), ConnectionManager())
        engine.bid_rate_per_sec = get_settings().bid_rate_per_sec
        engines[key] = engine
    return engine


def get_engine(request: Request, league: Annotated[League, Depends(current_league)]) -> AuctionEngine:
    return engine_for(request.app, league)


async def tick(
    request: Request,
    league: Annotated[League, Depends(current_league)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    """Run before every auction route: closes a lot whose clock already ran out."""
    await engine_for(request.app, league).tick(session)


Engine = Annotated[AuctionEngine, Depends(get_engine)]
