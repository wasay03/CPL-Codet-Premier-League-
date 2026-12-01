import re

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, or_, select, update

from ..auth import AdminUser, CurrentUser, Session
from ..engine.snapshot import load_positions, load_tiers, position_dict, settings_dict, tier_dict
from ..models import AuctionSettings, AuditLog, Lot, Player, Position, Team, Tier
from ..schemas import PositionIn, SettingsIn, TierIn
from .deps import Engine

router = APIRouter(tags=["settings"])


async def _out(session) -> dict:
    s = await session.get(AuctionSettings, 1, populate_existing=True)
    return settings_dict(s) | {
        "tiers": [tier_dict(t) for t in await load_tiers(session)],
        "positions": [position_dict(p) for p in await load_positions(session)],
    }


@router.get("/settings")
async def get_settings(session: Session, _: CurrentUser) -> dict:
    return await _out(session)


def _slug(name: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:12] or "category"
    key, n = base, 2
    while key in taken:
        key = f"{base[:12]}-{n}"
        n += 1
    return key


async def _apply_tiers(session, rows: list[TierIn]) -> None:
    """Make the categories match `rows`: update, add (no id) and remove (left out). List order is rank."""
    existing = {t.id: t for t in (await session.scalars(select(Tier))).all()}
    ids = [r.id for r in rows if r.id is not None]
    if len(ids) != len(set(ids)):
        raise HTTPException(422, "A category is listed twice")
    for i in ids:
        if i not in existing:
            raise HTTPException(422, f"Unknown category {i}")

    removed = [t for tid, t in existing.items() if tid not in ids]
    for t in removed:
        in_use = await session.scalar(
            select(func.count()).select_from(Player)
            .where(or_(Player.current_tier_id == t.id, Player.original_tier_id == t.id))
        )
        lots = await session.scalar(select(func.count()).select_from(Lot).where(Lot.tier_id == t.id))
        if in_use or lots:
            raise HTTPException(409, f"{t.name} still has players. Move them to another category first.")
        await session.delete(t)
    await session.flush()

    # Ranks are unique, so park every kept row on a negative rank before renumbering.
    kept = [existing[i] for i in ids]
    for n, t in enumerate(kept, start=1):
        t.rank = -n
    await session.flush()

    taken = {t.key for t in kept}
    for rank, r in enumerate(rows, start=1):
        if r.id is None:
            key = _slug(r.name, taken)
            taken.add(key)
            session.add(Tier(key=key, name=r.name.strip(), rank=rank, max_per_team=r.max_per_team,
                             base_price=r.base_price, bid_step=r.bid_step, color=r.color))
        else:
            t = existing[r.id]
            t.rank, t.name, t.max_per_team, t.base_price, t.bid_step, t.color = (
                rank, r.name.strip(), r.max_per_team, r.base_price, r.bid_step, r.color
            )
    await session.flush()


async def _apply_positions(session, rows: list[PositionIn]) -> None:
    existing = {p.id: p for p in (await session.scalars(select(Position))).all()}
    for r in rows:
        p = existing.get(r.id)
        if not p:
            raise HTTPException(422, f"Unknown position {r.id}")
        p.name, p.min_per_team, p.max_per_team = r.name.strip(), r.min_per_team, r.max_per_team


def _validate(body: SettingsIn, positions: list[Position]) -> None:
    if body.min_squad > body.max_squad:
        raise HTTPException(422, "Minimum squad can't be larger than the maximum")
    if body.tiers:
        quota = sum(t.max_per_team for t in body.tiers)
        if quota < body.min_squad:
            raise HTTPException(
                422, f"Category quotas add up to {quota}, fewer than the minimum squad of {body.min_squad}"
            )
    # Positions the request leaves out keep their current rule.
    rules = {p.id: (p.name, p.min_per_team, p.max_per_team) for p in positions}
    rules |= {p.id: (p.name, p.min_per_team, p.max_per_team) for p in body.positions}
    for name, lo, hi in rules.values():
        if lo > hi:
            raise HTTPException(422, f"{name}: the minimum can't be larger than the maximum")
    minimums = sum(lo for _, lo, _ in rules.values())
    if minimums > body.max_squad:
        raise HTTPException(
            422, f"Position minimums add up to {minimums}, more than the maximum squad of {body.max_squad}"
        )


@router.put("/settings")
async def put_settings(body: SettingsIn, user: AdminUser, session: Session, engine: Engine) -> dict:
    async with engine.lock:
        s = (await session.execute(select(AuctionSettings).where(AuctionSettings.id == 1).with_for_update())).scalar_one()
        if s.locked:
            raise HTTPException(409, "Rules are locked once the auction starts")
        _validate(body, await load_positions(session))
        s.purse = body.purse
        s.min_squad = body.min_squad
        s.max_squad = body.max_squad
        s.opening_timer_s = body.opening_timer_s
        s.reset_timer_s = body.reset_timer_s
        s.slabs_enabled = body.slabs_enabled
        s.slabs = sorted(
            ({"from": sl.from_, "step": sl.step} for sl in body.slabs), key=lambda x: x["from"]
        )
        s.accelerated_enabled = body.accelerated_enabled
        # An empty list leaves the categories (or positions) as they are.
        if body.tiers:
            await _apply_tiers(session, body.tiers)
        if body.positions:
            await _apply_positions(session, body.positions)
        await session.execute(update(Team).values(purse_remaining=body.purse))
        session.add(AuditLog(actor_user_id=user.id, action="rules_update", payload=body.model_dump(by_alias=True)))
        await session.commit()
    await engine.notify_settings_changed()
    return await _out(session)
