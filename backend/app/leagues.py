"""The leagues this one deployment serves. Each league lives in its own Postgres schema.

Cricket stays in `public` (where the live data already is); football has its own schema. Every API
route sits under /api/{league} and every socket under /ws/{league}, so nothing reaches a league by
accident.
"""

from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Request


@dataclass(frozen=True)
class League:
    key: str
    schema: str
    sport: Literal["cricket", "football"]
    name: str
    # Public player sign-up form (football only for now).
    registration: bool = False


LEAGUES: dict[str, League] = {
    "cricket": League(key="cricket", schema="public", sport="cricket", name="Codet Premier League"),
    "football": League(key="football", schema="football", sport="football", name="Codet Football League",
                       registration=True),
}
DEFAULT_LEAGUE = "cricket"


def league_or_404(key: str | None) -> League:
    league = LEAGUES.get(key or "")
    if league is None:
        raise HTTPException(404, "Unknown league")
    return league


def current_league(request: Request) -> League:
    """The league in the URL (/api/{league}/...)."""
    return league_or_404(request.path_params.get("league"))


LeagueDep = Annotated[League, Depends(current_league)]


def migration_league() -> League:
    """The league an Alembic run targets (`alembic -x league=football ...`; cricket by default)."""
    from alembic import context

    return league_or_404(context.get_x_argument(as_dictionary=True).get("league", DEFAULT_LEAGUE))


class LegacyLeaguePathMiddleware:
    """Serve URLs from before leagues existed: /api/players -> /api/cricket/players, /ws -> /ws/cricket.

    Keeps an open browser tab (or a bookmarked API URL) working through the upgrade. Paths that
    already name a league, and the league-free /api/health and /api/leagues, pass through.
    """

    GLOBAL = {"health", "leagues"}

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] in ("http", "websocket"):
            path: str = scope["path"]
            new = None
            if path == "/ws":
                new = f"/ws/{DEFAULT_LEAGUE}"
            elif path.startswith("/api/"):
                first = path[5:].split("/", 1)[0]
                if first and first not in LEAGUES and first not in self.GLOBAL:
                    new = f"/api/{DEFAULT_LEAGUE}/{path[5:]}"
            if new is not None:
                scope = dict(scope, path=new, raw_path=new.encode())
        await self.app(scope, receive, send)
