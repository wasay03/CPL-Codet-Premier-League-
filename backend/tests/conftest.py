import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://cpl:cpl@127.0.0.1:55450/cpl_test")
os.environ["DB_NULLPOOL"] = "true"
os.environ["REQUIRE_PASSWORD_CHANGE"] = "false"
os.environ["BID_RATE_PER_SEC"] = "1000"
# Tests fire requests far faster than people do; the rate-limit tests set tight limits themselves.
os.environ["API_RATE_PER_SEC"] = "100000"
os.environ["API_BURST"] = "100000"
os.environ["BCRYPT_ROUNDS"] = "4"
os.environ["STATIC_DIR"] = "/nonexistent"

import httpx  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db import engine, sessionmaker_for  # noqa: E402
from app.leagues import LEAGUES  # noqa: E402
from app.main import app  # noqa: E402
from app.routers.deps import engine_for  # noqa: E402
from app.seed import seed  # noqa: E402
from app.security import reset_guards  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]
TABLES = (
    "bids, nominations, audit_log, registrations, lots, players, users, auction_state, settings, teams, tiers, "
    "positions, images"
)
PASSWORDS = {
    "admin": "cpl-admin", "owner1": "cpl-owner1", "owner2": "cpl-owner2", "owner3": "cpl-owner3",
    "viewer": "cpl-viewer",
}


@pytest.fixture(scope="session")
def migrated_db():
    env = os.environ.copy()
    run = lambda *a: subprocess.run([sys.executable, "-m", "alembic", *a], cwd=BACKEND, env=env, check=True,
                                    capture_output=True)
    for league in ("football", "cricket"):
        run("-x", f"league={league}", "downgrade", "base")
    for league in ("cricket", "football"):
        run("-x", f"league={league}", "upgrade", "head")
    yield


@pytest.fixture
async def fresh_data(migrated_db):
    for league in LEAGUES.values():
        async with engine.begin() as conn:
            await conn.execute(text(f'SET LOCAL search_path TO "{league.schema}"'))
            await conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
            await conn.run_sync(lambda c, key=league.key: seed(c, key, demo_players=True))
    yield


# The league a test module talks to: set `LEAGUE = "football"` at module level (cricket by default).
# Requests to /api/... are sent to /api/{league}/..., and sql() runs in that league's schema.
_current = {"league": "cricket"}


def module_league(request) -> str:
    return getattr(request.module, "LEAGUE", "cricket")


@pytest.fixture
async def client(fresh_data, request):
    # Each test runs on its own event loop; fresh engines keep their asyncio.Lock from being
    # bound to a previous test's loop (which raises once two calls contend for it).
    app.state.engines = {}
    reset_guards()
    league = _current["league"] = module_league(request)

    async def to_league(req: httpx.Request) -> None:
        parts = req.url.path.split("/")
        if league != "cricket" and len(parts) > 2 and parts[1] == "api" and parts[2] not in (*LEAGUES, "health", "leagues"):
            req.url = req.url.copy_with(path=f"/api/{league}/" + "/".join(parts[2:]))

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test",
                                     event_hooks={"request": [to_league]}) as c:
            yield c


@pytest.fixture
def eng(client):
    return engine_for(app, _current["league"])


async def login(client: httpx.AsyncClient, username: str) -> dict:
    r = await client.post("/api/auth/login", json={"username": username, "password": PASSWORDS[username]})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture
async def auth(client):
    return {u: await login(client, u) for u in PASSWORDS}


async def sql(query: str, **params):
    schema = LEAGUES[_current["league"]].schema
    async with sessionmaker_for(_current["league"])() as s:
        await s.execute(text(f'SET LOCAL search_path TO "{schema}"'))
        res = await s.execute(text(query), params)
        await s.commit()
        try:
            return res.all()
        except Exception:
            return None
