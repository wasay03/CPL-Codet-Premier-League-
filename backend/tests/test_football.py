"""Football edition: registration, approval, categories, positions, accelerated round and squad fill."""

import random

import pytest

from sqlalchemy import select

from app import security
from app.db import sessionmaker_for
from app.models import User

from .conftest import sql
from .test_football_auction import admin_post, bid, set_rules, state

GK, DEF, MID, FWD = 1, 2, 3, 4

LEAGUE = "football"


async def open_registration(client, auth, open_=True):
    r = await client.put("/api/registrations/open", json={"open": open_}, headers=auth["admin"])
    assert r.status_code == 200, r.text


async def register(client, name="Sami Khan", email="sami@example.com", position_id=GK, **extra):
    body = {"name": name, "email": email, "position_id": position_id, "description": "Safe hands"} | extra
    return await client.post("/api/register", json=body)


async def registrations(client, auth, status=None):
    url = "/api/registrations" + (f"?status={status}" if status else "")
    return (await client.get(url, headers=auth["admin"])).json()


# ------------------------------------------------------------------ registration


async def test_register_flow_and_limits(client, auth):
    info = (await client.get("/api/register/info")).json()
    assert info["open"] is False and [p["short"] for p in info["positions"]] == ["GK", "DEF", "MID", "FWD"]
    assert (await register(client)).status_code == 403  # closed until the admin opens it

    await open_registration(client, auth)
    assert (await client.get("/api/register/info")).json()["open"] is True
    r = await register(client, name="  Sami\x07 Khan  ", email="Sami@Example.com")
    assert r.status_code == 201
    r = await register(client, name="Other", email="SAMI@example.COM")
    assert r.status_code == 409  # same email, any case
    assert (await register(client, email="not-an-email")).status_code == 422
    assert (await register(client, email="x@example.com", position_id=99)).status_code == 422
    assert (await register(client, email="y@example.com", description="   ")).status_code == 422

    data = await registrations(client, auth, "pending")
    assert data["counts"]["pending"] == 1
    reg = data["items"][0]
    assert reg["name"] == "Sami Khan" and reg["email"] == "sami@example.com" and reg["status"] == "pending"
    assert (await client.get("/api/registrations/summary", headers=auth["admin"])).json() == {"pending": 1}


async def test_honeypot_and_rate_limit(client, auth):
    await open_registration(client, auth)
    r = await register(client, email="bot@example.com", website="http://spam")
    assert r.status_code == 201
    assert (await registrations(client, auth))["counts"]["pending"] == 0  # silently dropped

    security.guards.register_ip = security.SlidingWindow(1, 3600)
    assert (await register(client, email="a@example.com")).status_code == 201
    r = await register(client, email="b@example.com")
    assert r.status_code == 429 and "retry-after" in r.headers


async def test_pending_cap(client, auth, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "registration_max_pending", 1)
    await open_registration(client, auth)
    assert (await register(client, email="a@example.com")).status_code == 201
    assert (await register(client, email="b@example.com")).status_code == 503


async def test_only_admin_sees_registrations(client, auth):
    for who in ("owner1", "viewer"):
        assert (await client.get("/api/registrations", headers=auth[who])).status_code == 403
        assert (await client.put("/api/registrations/open", json={"open": True}, headers=auth[who])).status_code == 403
    assert (await client.get("/api/registrations")).status_code == 401


async def test_approve_reject_reopen_and_remove(client, auth):
    a = auth["admin"]
    await open_registration(client, auth)
    for i, pos in enumerate((GK, DEF, MID)):
        assert (await register(client, name=f"Player {i}", email=f"p{i}@example.com", position_id=pos)).status_code == 201
    ids = [r["id"] for r in (await registrations(client, auth))["items"]]

    # Fix a position before approving.
    r = await client.patch(f"/api/registrations/{ids[2]}", json={"position_id": FWD}, headers=a)
    assert r.json()["position_id"] == FWD

    before = [p["id"] for p in (await client.get("/api/players?tier=3", headers=a)).json()]
    r = await client.post("/api/registrations/approve", json={"ids": [ids[1], ids[0]], "tier_id": 3}, headers=a)
    assert r.json() == {"approved": 2}
    gold = (await client.get("/api/players?tier=3", headers=a)).json()
    assert [p["id"] for p in gold][: len(before)] == before  # appended at the back, in the order ticked
    assert [(p["name"], p["position_id"], p["note"]) for p in gold[-2:]] == [
        ("Player 1", DEF, "Safe hands"), ("Player 0", GK, "Safe hands")]
    assert (await client.post("/api/registrations/approve", json={"ids": [ids[0]], "tier_id": 3},
                              headers=a)).status_code == 409  # already approved
    assert (await client.patch(f"/api/registrations/{ids[0]}", json={"name": "X Y"}, headers=a)).status_code == 409

    r = await client.post(f"/api/registrations/{ids[2]}/reject", json={"reason": "Not a member"}, headers=a)
    assert r.json()["status"] == "rejected" and r.json()["reject_reason"] == "Not a member"
    assert (await client.post(f"/api/registrations/{ids[2]}/reopen", headers=a)).json()["status"] == "pending"

    # Removing an approved player sends the sign-up back to Pending.
    approved = (await registrations(client, auth, "approved"))["items"]
    assert {x["tier_id"] for x in approved} == {3}
    assert (await client.delete(f"/api/players/{approved[0]['player_id']}", headers=a)).status_code == 204
    data = await registrations(client, auth)
    assert data["counts"] == {"pending": 2, "approved": 1, "rejected": 0}


async def test_start_closes_registration_and_freezes_the_pool(client, auth):
    a = auth["admin"]
    await open_registration(client, auth)
    await register(client)
    rid = (await registrations(client, auth))["items"][0]["id"]
    await admin_post(client, auth, "start")
    assert (await client.get("/api/register/info")).json()["open"] is False
    assert (await register(client, email="late@example.com")).status_code == 403
    r = await client.put("/api/registrations/open", json={"open": True}, headers=a)
    assert r.status_code == 409
    r = await client.post("/api/registrations/approve", json={"ids": [rid], "tier_id": 3}, headers=a)
    assert r.status_code == 409


async def test_emails_never_leave_the_admin_screens(client, auth):
    a = auth["admin"]
    await open_registration(client, auth)
    await register(client, email="secret.person@example.com")
    rid = (await registrations(client, auth))["items"][0]["id"]
    await client.post("/api/registrations/approve", json={"ids": [rid], "tier_id": 5}, headers=a)
    viewer = auth["viewer"]
    for url in ("/api/auction/state", "/api/players", "/api/teams", "/api/auction/history", "/api/settings"):
        r = await client.get(url, headers=viewer)
        assert r.status_code == 200 and "secret.person" not in r.text, url
    assert "secret.person" not in (await client.get("/api/export/results.csv", headers=a)).text
    assert "secret.person" not in (await client.get("/api/audit", headers=a)).text
    assert "secret.person" in (await client.get("/api/registrations/export.csv", headers=a)).text


async def test_registration_export_neutralises_formulas_and_delete_all(client, auth):
    a = auth["admin"]
    await open_registration(client, auth)
    await register(client, name="=HYPERLINK(1)", email="f@example.com", description="+cmd")
    csv = (await client.get("/api/registrations/export.csv", headers=a)).text
    assert "'=HYPERLINK(1)" in csv and "'+cmd" in csv
    r = await client.post("/api/registrations/delete-all", json={"confirm": "nope"}, headers=a)
    assert r.status_code == 422
    r = await client.post("/api/registrations/delete-all", json={"confirm": "DELETE"}, headers=a)
    assert r.json() == {"deleted": 1}
    assert (await registrations(client, auth))["items"] == []


# ------------------------------------------------------------------ categories and positions


async def get_settings(client, auth):
    return (await client.get("/api/settings", headers=auth["admin"])).json()


async def put_settings(client, auth, s):
    return await client.put("/api/settings", json=s, headers=auth["admin"])


async def test_category_editor(client, auth):
    s = await get_settings(client, auth)
    assert [t["color"] for t in s["tiers"]] == ["indigo", "sky", "amber", "zinc", "emerald"]
    # Add a category at the top and reorder: Elite first, then the rest reversed.
    s["tiers"] = [{"name": "Elite", "max_per_team": 1, "base_price": 300, "bid_step": 25, "color": "rose"}] + s["tiers"][::-1]
    r = await put_settings(client, auth, s)
    assert r.status_code == 200, r.text
    tiers = r.json()["tiers"]
    assert [t["name"] for t in tiers] == ["Elite", "Emerging", "Silver", "Gold", "Diamond", "Platinum"]
    assert [t["rank"] for t in tiers] == [1, 2, 3, 4, 5, 6] and tiers[0]["key"] == "elite"

    # A category with players can't be removed; an empty one can.
    s = r.json()
    r = await put_settings(client, auth, s | {"tiers": [t for t in s["tiers"] if t["name"] != "Gold"]})
    assert r.status_code == 409 and "Gold" in r.json()["detail"]
    r = await put_settings(client, auth, s | {"tiers": [t for t in s["tiers"] if t["name"] != "Elite"]})
    assert r.status_code == 200 and len(r.json()["tiers"]) == 5

    # The new order is the auction order: Emerging comes first now.
    await admin_post(client, auth, "start")
    lot = await admin_post(client, auth, "next")
    assert lot["opening_price"] == 10


async def test_rules_validation(client, auth):
    s = await get_settings(client, auth)
    low = [t | {"max_per_team": 1} for t in s["tiers"]]  # 5 places < squad of 8
    r = await put_settings(client, auth, s | {"tiers": low})
    assert r.status_code == 422 and "quotas" in r.json()["detail"]
    pos = [p | {"min_per_team": 3, "max_per_team": 8} for p in s["positions"]]  # 12 > 8
    r = await put_settings(client, auth, s | {"positions": pos})
    assert r.status_code == 422 and "minimums" in r.json()["detail"]
    bad = [p | ({"min_per_team": 2} if p["key"] == "gk" else {}) for p in s["positions"]]  # GK min 2 > max 1
    assert (await put_settings(client, auth, s | {"positions": bad})).status_code == 422
    ok = [p | ({"max_per_team": 2} if p["key"] == "gk" else {}) for p in s["positions"]]
    r = await put_settings(client, auth, s | {"positions": ok})
    assert r.status_code == 200 and r.json()["positions"][0]["max_per_team"] == 2


async def keep_only(names):
    await sql("delete from players where name <> all(:n)", n=list(names))


async def pick(client, auth, name):
    """Open a lot for the queued player called `name`."""
    snap = await state(client, auth)
    pid = next(p["id"] for q in snap["queues"].values() for p in q if p["name"] == name)
    return await admin_post(client, auth, "next", mode="pick", player_id=pid)


async def test_goalkeeper_cap_and_needed_places(client, auth):
    # Squads of 3 that need a GK and a DEF: only one place is free for anyone else.
    await keep_only(["Ayaan Malik", "Bilal Qureshi",                       # Platinum FWD, MID
                     "Daniyal Shah", "Moiz Ahmed", "Junaid Iqbal",          # Diamond GK, MID, DEF
                     "Omer Farooq"])                                        # Gold GK
    await set_rules(client, auth, min_squad=3, max_squad=3)
    await admin_post(client, auth, "start")

    lot = await pick(client, auth, "Ayaan Malik")
    assert (await bid(client, auth, "owner1", lot["lot_id"], 200)).status_code == 200
    await admin_post(client, auth, "hammer")
    snap = await state(client, auth)
    assert snap["teams"][0]["needs"] == {"gk": 1, "def": 1} and snap["teams"][0]["short_by"] == 2

    lot = await pick(client, auth, "Bilal Qureshi")
    assert (await bid(client, auth, "owner1", lot["lot_id"], 200)).json()["detail"] == "TIER_FULL"
    assert (await bid(client, auth, "owner2", lot["lot_id"], 200)).status_code == 200
    await admin_post(client, auth, "hammer")

    # owner1 has 1 player and 2 places left, both owed to GK and DEF: a midfielder is refused.
    lot = await pick(client, auth, "Moiz Ahmed")
    assert (await bid(client, auth, "owner1", lot["lot_id"], 100)).json()["detail"] == "POSITION_NEEDED"
    assert (await bid(client, auth, "owner3", lot["lot_id"], 100)).status_code == 200
    await admin_post(client, auth, "hammer")

    lot = await pick(client, auth, "Daniyal Shah")
    assert (await bid(client, auth, "owner1", lot["lot_id"], 100)).status_code == 200
    await admin_post(client, auth, "hammer")
    lot = await pick(client, auth, "Junaid Iqbal")
    assert (await bid(client, auth, "owner2", lot["lot_id"], 100)).status_code == 200
    await admin_post(client, auth, "hammer")

    # A second keeper: owner1 is at the GK cap of 1.
    lot = await pick(client, auth, "Omer Farooq")
    assert (await bid(client, auth, "owner1", lot["lot_id"], 50)).json()["detail"] == "POSITION_FULL"
    assert (await bid(client, auth, "owner2", lot["lot_id"], 50)).status_code == 200


async def test_keepers_nobody_can_buy_skip_to_pool(client, auth):
    await keep_only(["Daniyal Shah", "Junaid Iqbal", "Omer Farooq", "Zaid Anwar", "Noman Yousuf"])
    await admin_post(client, auth, "start")
    for owner, name, price in (("owner1", "Daniyal Shah", 100), ("owner2", "Omer Farooq", 50)):
        # Junaid (DEF) goes unsold whenever he is in the way, so the keepers come up in order.
        snap = await state(client, auth)
        while not any(p["name"] == name for p in snap["queues"][str(snap["active_tier_id"])]):
            await pick(client, auth, "Junaid Iqbal")
            await admin_post(client, auth, "hammer")
            snap = await state(client, auth)
        lot = await pick(client, auth, name)
        assert (await bid(client, auth, owner, lot["lot_id"], price)).status_code == 200
        await admin_post(client, auth, "hammer")
    snap = await state(client, auth)
    while not any(p["name"] == "Zaid Anwar" for p in snap["queues"][str(snap["active_tier_id"])]):
        await pick(client, auth, "Junaid Iqbal")
        await admin_post(client, auth, "hammer")
        snap = await state(client, auth)
    lot = await pick(client, auth, "Zaid Anwar")
    assert (await bid(client, auth, "owner3", lot["lot_id"], 25)).status_code == 200
    await admin_post(client, auth, "hammer")

    # Every team now has its keeper, so the last keeper skips the block and goes to the pool.
    snap = await state(client, auth)
    assert [p["name"] for p in snap["unsold_pool"]] == ["Noman Yousuf"]
    assert snap["unsold_pool"][0]["drop_count"] == 0
    assert all(p["name"] != "Noman Yousuf" for q in snap["queues"].values() for p in q)
    assert snap["position_supply"][str(GK)] == 1
    audit = (await client.get("/api/audit", headers=auth["admin"])).json()
    assert any(a["action"] == "players_skipped" for a in audit)


async def test_accelerated_round_ignores_category_quota(client, auth):
    """A team with its Emerging slots full can still buy in the accelerated round (rule 5)."""
    await keep_only(["Noman Yousuf", "Owais Rafiq", "Qasim Rehman", "Rehan Zafar"])  # all Emerging
    await admin_post(client, auth, "start")
    for _ in range(2):  # owner1 takes both Emerging slots (GK + MID or similar)
        lot = await admin_post(client, auth, "next")
        await bid(client, auth, "owner1", lot["lot_id"], 10)
        await admin_post(client, auth, "hammer")
    # The other two go unsold -> pool.
    while (await client.post("/api/auction/next", headers=auth["admin"])).status_code == 200:
        await admin_post(client, auth, "hammer")
    snap = await state(client, auth)
    assert len(snap["unsold_pool"]) == 2
    pool_ids = [p["id"] for p in snap["unsold_pool"]]
    await client.post("/api/auction/nominations", json={"player_ids": pool_ids}, headers=auth["owner1"])
    await admin_post(client, auth, "accelerated/start")
    snap = await state(client, auth)
    assert snap["status"] == "accelerated" and snap["queued_count"] >= 1
    lot = await admin_post(client, auth, "next")
    r = await bid(client, auth, "owner1", lot["lot_id"], 10)
    assert r.status_code == 200, r.text  # Emerging quota (2) is full but doesn't apply here


# ------------------------------------------------------------------ squad fill


async def finish_main_round_unsold(client, auth):
    while (await client.post("/api/auction/next", headers=auth["admin"])).status_code == 200:
        await admin_post(client, auth, "hammer")


async def test_allotment(client, auth):
    a = auth["admin"]
    await keep_only(["Daniyal Shah", "Junaid Iqbal", "Moiz Ahmed"])  # GK, DEF, MID in Diamond
    r = await client.post("/api/auction/allot", json={"team_id": 1, "player_id": 1}, headers=a)
    assert r.status_code == 409  # not started
    await admin_post(client, auth, "start")
    await finish_main_round_unsold(client, auth)
    snap = await state(client, auth)
    assert len(snap["unsold_pool"]) == 3
    gk = next(p for p in snap["unsold_pool"] if p["position_id"] == GK)
    mid = next(p for p in snap["unsold_pool"] if p["position_id"] == MID)

    r = await client.post("/api/auction/allot", json={"team_id": 2, "player_id": gk["id"]}, headers=auth["owner1"])
    assert r.status_code == 403
    ev = await admin_post(client, auth, "allot", team_id=2, player_id=gk["id"])
    assert ev["round"] == "allotment" and ev["price"] == 10 and ev["team_id"] == 2
    snap = await state(client, auth)
    t2 = snap["teams"][1]
    assert t2["purse_remaining"] == 1490 and t2["position_counts"] == {str(GK): 1}
    assert gk["id"] not in [p["id"] for p in snap["unsold_pool"]]
    r = await client.post("/api/auction/allot", json={"team_id": 2, "player_id": gk["id"]}, headers=a)
    assert r.status_code == 422 and r.json()["code"] == "NOT_IN_POOL"

    hist = (await client.get("/api/auction/history", headers=a)).json()
    assert hist[0]["round"] == "allotment" and hist[0]["status"] == "sold"
    csv = (await client.get("/api/export/results.csv", headers=a)).text
    assert "Goalkeeper" in csv and ",allotment" in csv

    # Undo sends the player back to the pool, not the queue.
    undone = await admin_post(client, auth, "undo-sale")
    assert undone["player_id"] == gk["id"]
    snap = await state(client, auth)
    assert gk["id"] in [p["id"] for p in snap["unsold_pool"]] and snap["queued_count"] == 0
    assert snap["teams"][1]["purse_remaining"] == 1500

    # Position rules apply: with max squad 2, a team needing GK + DEF can't take a midfielder.
    await sql("update settings set min_squad = 2, max_squad = 2")
    r = await client.post("/api/auction/allot", json={"team_id": 1, "player_id": mid["id"]}, headers=a)
    assert r.status_code == 409 and r.json()["code"] == "POSITION_NEEDED"


@pytest.mark.parametrize("seed", [11, 23, 42])
async def test_full_auction_with_squad_fill(client, auth, eng, seed):
    """Random bots through every category, then the admin fills short squads from the pool.

    At the end every team has exactly 8 players, one keeper and at least one defender; no purse is
    negative and no category quota was broken in the main round.
    """
    rng = random.Random(seed)
    async with sessionmaker_for("football")() as s:
        owners = (await s.scalars(select(User).where(User.role == "owner"))).all()
    await admin_post(client, auth, "start")
    while True:
        r = await client.post("/api/auction/next", json={"mode": "random"}, headers=auth["admin"])
        if r.status_code != 200:
            assert r.json()["code"] == "QUEUE_EMPTY", r.text
            break
        lot_id, amount = r.json()["lot_id"], r.json()["opening_price"]
        for _ in range(rng.randint(0, 6)):
            ok, _reason, ev = await eng.place_bid(rng.choice(owners), lot_id, amount)
            if ok:
                amount = ev["next_bid"]
        await admin_post(client, auth, "hammer")
        if (await sql("select status from auction_state"))[0][0] == "finished":
            break

    snap = await state(client, auth)
    tiers = {t["id"]: t for t in snap["tiers"]}
    for team in snap["teams"]:
        for tier_id, n in team["tier_counts"].items():
            assert n <= tiers[int(tier_id)]["max_per_team"]

    # Squad fill: give each short team the pool players it can legally take.
    for _ in range(30):
        snap = await state(client, auth)
        short = [t for t in snap["teams"] if t["short_by"] > 0]
        if not short:
            break
        placed = False
        for team in short:
            needed = {p["id"] for p in snap["positions"] if p["key"] in team["needs"]}
            pool = sorted(snap["unsold_pool"], key=lambda p: p["position_id"] not in needed)
            for p in pool:
                r = await client.post("/api/auction/allot", json={"team_id": team["id"], "player_id": p["id"]},
                                      headers=auth["admin"])
                if r.status_code == 200:
                    placed = True
                    break
        assert placed, "squad fill got stuck"

    snap = await state(client, auth)
    assert snap["status"] == "finished"
    gk_id = next(p["id"] for p in snap["positions"] if p["key"] == "gk")
    def_id = next(p["id"] for p in snap["positions"] if p["key"] == "def")
    for team in snap["teams"]:
        assert team["squad_size"] == 8, team["name"]
        assert team["position_counts"].get(str(gk_id)) == 1
        assert team["position_counts"].get(str(def_id), 0) >= 1
        assert team["purse_remaining"] >= 0
        assert team["purse_remaining"] + sum(p["sold_price"] for p in team["squad"]) == 1500
