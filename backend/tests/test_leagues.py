"""One deployment, two leagues: each league's data, logins, engine and sockets stay separate."""

import asyncio

import httpx
import pytest
import websockets

from .conftest import PASSWORDS
from .test_ws import live_server, recv_until  # noqa: F401  (live_server is a fixture)


async def login(client, league: str, username: str) -> dict:
    r = await client.post(f"/api/{league}/auth/login", json={"username": username, "password": PASSWORDS[username]})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


async def test_league_list_is_public(client):
    r = await client.get("/api/leagues")
    assert r.status_code == 200
    leagues = {lg["key"]: lg for lg in r.json()}
    assert leagues["cricket"] == {"key": "cricket", "name": "Codet Premier League", "sport": "cricket",
                                       "status": "not_started", "registration": False, "registration_open": False}
    assert leagues["football"]["name"] == "Codet Football League" and leagues["football"]["registration"] is True


async def test_unknown_league_is_404(client):
    assert (await client.post("/api/hockey/auth/login", json={"username": "a", "password": "b"})).status_code == 404


async def test_each_league_has_its_own_data(client):
    c = await login(client, "cricket", "admin")
    f = await login(client, "football", "admin")
    cricket = (await client.get("/api/cricket/players", headers=c)).json()
    football = (await client.get("/api/football/players", headers=f)).json()
    assert len(cricket) == 41 and len(football) == 30
    assert {p["name"] for p in cricket}.isdisjoint({p["name"] for p in football})
    assert all(p["position_id"] is None for p in cricket) and all(p["position_id"] for p in football)
    cs = (await client.get("/api/cricket/auction/state", headers=c)).json()
    fs = (await client.get("/api/football/auction/state", headers=f)).json()
    assert cs["settings"]["max_squad"] == 9 and fs["settings"]["max_squad"] == 8
    assert cs["positions"] == [] and len(fs["positions"]) == 4


async def test_tokens_only_work_in_their_own_league(client):
    c = await login(client, "cricket", "owner1")
    f = await login(client, "football", "owner1")
    assert (await client.get("/api/football/me", headers=c)).status_code == 401
    assert (await client.get("/api/cricket/me", headers=f)).status_code == 401
    assert (await client.get("/api/football/me", headers=f)).status_code == 200
    # Old unprefixed URLs are the cricket league.
    assert (await client.get("/api/me", headers=c)).status_code == 200
    assert (await client.get("/api/me", headers=f)).status_code == 401


async def test_legacy_token_without_league_is_cricket(client):
    import jwt

    from app.config import get_settings

    c = await login(client, "cricket", "admin")
    payload = jwt.decode(c["Authorization"][7:], get_settings().jwt_secret, algorithms=["HS256"])
    assert payload["lg"] == "cricket"
    del payload["lg"]
    old = {"Authorization": "Bearer " + jwt.encode(payload, get_settings().jwt_secret, algorithm="HS256")}
    assert (await client.get("/api/cricket/me", headers=old)).status_code == 200
    assert (await client.get("/api/football/me", headers=old)).status_code == 401


async def test_auctions_run_side_by_side(client):
    ca, fa = await login(client, "cricket", "admin"), await login(client, "football", "admin")
    co = await login(client, "cricket", "owner1")
    for lg, h in (("cricket", ca), ("football", fa)):
        assert (await client.post(f"/api/{lg}/auction/start", headers=h)).status_code == 200
    c_lot = (await client.post("/api/cricket/auction/next", headers=ca)).json()
    f_lot = (await client.post("/api/football/auction/next", headers=fa)).json()
    assert (await client.post("/api/cricket/auction/bid", json={"lot_id": c_lot["lot_id"], "amount": 200},
                              headers=co)).status_code == 200
    await client.post("/api/cricket/auction/hammer", headers=ca)
    cs = (await client.get("/api/cricket/auction/state", headers=ca)).json()
    fs = (await client.get("/api/football/auction/state", headers=fa)).json()
    assert cs["teams"][0]["purse_remaining"] == 1800  # cricket: Rs 200M - Rs 20M
    assert all(t["squad_size"] == 0 for t in fs["teams"]) and fs["lot"]["id"] == f_lot["lot_id"]
    assert all(t["purse_remaining"] == 1500 for t in fs["teams"])


async def test_registration_only_in_football(client):
    assert (await client.get("/api/cricket/register/info")).status_code == 404
    assert (await client.get("/api/football/register/info")).status_code == 200
    c = await login(client, "cricket", "admin")
    assert (await client.get("/api/cricket/registrations", headers=c)).status_code == 404


async def test_cricket_players_keep_cricket_fields(client):
    c = await login(client, "cricket", "admin")
    r = await client.post("/api/cricket/players", json={"name": "Opener", "tier_id": 3, "role": "batter",
                                                        "batting_style": "Right-hand bat"}, headers=c)
    assert r.status_code == 201 and r.json()["role"] == "batter" and r.json()["position_id"] is None
    f = await login(client, "football", "admin")
    r = await client.post("/api/football/players", json={"name": "Striker", "tier_id": 3}, headers=f)
    assert r.status_code == 422  # football needs a position


async def test_sockets_are_per_league(live_server):  # noqa: F811
    async def tok(league, user):
        async with httpx.AsyncClient() as c:
            r = await c.post(f"http://{live_server}/api/{league}/auth/login",
                             json={"username": user, "password": PASSWORDS[user]})
            return r.json()["token"]

    cricket = await tok("cricket", "owner1")
    football = await tok("football", "owner1")
    # A cricket token can't open the football room.
    async with websockets.connect(f"ws://{live_server}/ws/football?token={cricket}") as ws:
        with pytest.raises(websockets.ConnectionClosed) as closed:
            await asyncio.wait_for(ws.recv(), 5)
        assert closed.value.rcvd.code == 4401
    async with websockets.connect(f"ws://{live_server}/ws/football?token={football}") as ws:
        msg = await recv_until(ws, "state")
        assert msg["data"]["settings"]["max_squad"] == 8
    async with websockets.connect(f"ws://{live_server}/ws?token={cricket}") as ws:  # old URL = cricket
        msg = await recv_until(ws, "state")
        assert msg["data"]["settings"]["max_squad"] == 9
