"""Public player registration and the admin's review of sign-ups.

The form is the only public write endpoint, so it has its own limits: a per-IP hourly budget, a cap
on pending sign-ups and a honeypot field. Emails are only ever returned to the admin.
"""

import csv
import io

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from .. import security
from ..auth import AdminUser, Session
from ..config import get_settings
from ..engine.snapshot import load_positions, ms, now_utc
from ..leagues import League, current_league
from ..models import AuctionSettings, AuctionState, AuditLog, Player, Position, Registration, Team, Tier
from ..schemas import ApproveIn, ConfirmIn, RegisterIn, RegistrationOpenIn, RegistrationPatch, RejectIn
from .deps import Engine

def registration_enabled(league: Annotated[League, Depends(current_league)]) -> League:
    """Sign-ups exist only in leagues that use them (football); elsewhere these routes are 404."""
    if not league.registration:
        raise HTTPException(404, "This league doesn't use player registration")
    return league


router = APIRouter(tags=["registrations"], dependencies=[Depends(registration_enabled)])

STATUSES = ("pending", "approved", "rejected")


def _cell(v: str | None) -> str:
    """Neutralise spreadsheet formulas in text the public typed (=, +, -, @ open a formula in Excel)."""
    v = v or ""
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


async def _started(session) -> bool:
    state = await session.get(AuctionState, 1)
    return state is not None and state.status != "not_started"


async def _is_open(session) -> bool:
    s = await session.get(AuctionSettings, 1, populate_existing=True)
    return bool(s and s.registration_open) and not await _started(session)


# ---------------------------------------------------------------------- public


@router.get("/register/info")
async def register_info(session: Session) -> dict:
    return {
        "open": await _is_open(session),
        "positions": [
            {"id": p.id, "key": p.key, "name": p.name, "short": p.short} for p in await load_positions(session)
        ],
    }


@router.post("/register", status_code=201)
async def register(body: RegisterIn, request: Request, session: Session) -> dict:
    guards = security.guards
    ip = security.client_ip(request.scope)
    # The hourly budget is per IP across leagues: a script can't double it by switching league.
    if (wait := guards.register_ip.blocked_for(ip)) is not None:
        after = security.retry_after(wait)
        raise HTTPException(429, "Too many sign-ups from this network. Try again later.",
                            headers={"Retry-After": after})
    guards.register_ip.add(ip)

    if body.website:  # honeypot: look successful, save nothing
        return {"ok": True}
    if not await _is_open(session):
        raise HTTPException(403, "Registration is closed")
    if not await session.get(Position, body.position_id):
        raise HTTPException(422, "Pick a position")
    pending = await session.scalar(
        select(func.count()).select_from(Registration).where(Registration.status == "pending")
    )
    if (pending or 0) >= get_settings().registration_max_pending:
        raise HTTPException(503, "Registration is busy right now. Please try again later.")

    email = str(body.email).strip().lower()
    taken = await session.scalar(select(Registration.id).where(Registration.email == email))
    if taken:
        raise HTTPException(409, "This email is already registered. Contact the organiser to change your details.")
    session.add(Registration(name=body.name, email=email, position_id=body.position_id,
                             description=body.description, status="pending"))
    try:
        await session.commit()
    except IntegrityError:
        raise HTTPException(409, "This email is already registered. Contact the organiser to change your details.")
    return {"ok": True}


# ---------------------------------------------------------------------- admin


def _reg_dict(r: Registration, tier_id: int | None) -> dict:
    return {
        "id": r.id,
        "name": r.name,
        "email": r.email,
        "position_id": r.position_id,
        "description": r.description,
        "status": r.status,
        "reject_reason": r.reject_reason,
        "player_id": r.player_id,
        "tier_id": tier_id,
        "created_at": ms(r.created_at),
        "reviewed_at": ms(r.reviewed_at),
    }


async def _get(session, reg_id: int) -> Registration:
    r = await session.get(Registration, reg_id)
    if not r:
        raise HTTPException(404, "Registration not found")
    return r


@router.get("/registrations")
async def list_registrations(_: AdminUser, session: Session, status: str | None = None) -> dict:
    q = (
        select(Registration, Player.current_tier_id)
        .outerjoin(Player, Player.id == Registration.player_id)
        .order_by(Registration.created_at, Registration.id)
    )
    if status:
        q = q.where(Registration.status == status)
    items = [_reg_dict(r, tier_id) for r, tier_id in (await session.execute(q)).all()]
    counts = dict.fromkeys(STATUSES, 0) | {
        st: n for st, n in (await session.execute(
            select(Registration.status, func.count()).group_by(Registration.status)
        )).all()
    }
    # Everyone in the auction pool, per position (sign-ups and players the admin added directly).
    in_pool = {
        str(pid): n for pid, n in (await session.execute(
            select(Player.position_id, func.count()).group_by(Player.position_id)
        )).all()
    }
    teams = await session.scalar(select(func.count()).select_from(Team)) or 0
    return {
        "items": items,
        "counts": counts,
        "pool_by_position": in_pool,
        "teams": teams,
        "open": await _is_open(session),
        "started": await _started(session),
    }


@router.get("/registrations/summary")
async def registrations_summary(_: AdminUser, session: Session) -> dict:
    pending = await session.scalar(
        select(func.count()).select_from(Registration).where(Registration.status == "pending")
    )
    return {"pending": pending or 0}


@router.put("/registrations/open")
async def set_open(body: RegistrationOpenIn, user: AdminUser, session: Session) -> dict:
    if body.open and await _started(session):
        raise HTTPException(409, "Registration can't reopen once the auction has started")
    s = await session.get(AuctionSettings, 1)
    s.registration_open = body.open
    session.add(AuditLog(actor_user_id=user.id, action="registration_open", payload={"open": body.open}))
    await session.commit()
    return {"open": body.open}


@router.patch("/registrations/{reg_id}")
async def patch_registration(reg_id: int, body: RegistrationPatch, _: AdminUser, session: Session) -> dict:
    r = await _get(session, reg_id)
    if r.status == "approved":
        raise HTTPException(409, "This player is already approved. Edit them on the Players screen.")
    data = body.model_dump(exclude_unset=True)
    if data.get("position_id") is not None and not await session.get(Position, data["position_id"]):
        raise HTTPException(422, "Unknown position")
    for field, value in data.items():
        if value is not None:
            setattr(r, field, value)
    await session.commit()
    return _reg_dict(r, None)


@router.post("/registrations/approve")
async def approve(body: ApproveIn, user: AdminUser, session: Session, engine: Engine) -> dict:
    async with engine.lock:
        if await _started(session):
            raise HTTPException(409, "The auction has started, so the pool is fixed")
        tier = await session.get(Tier, body.tier_id)
        if not tier:
            raise HTTPException(422, "Pick a category")
        ids = list(dict.fromkeys(body.ids))
        regs = (await session.scalars(
            select(Registration).where(Registration.id.in_(ids)).with_for_update()
        )).all()
        if len(regs) != len(ids):
            raise HTTPException(404, "Registration not found")
        if any(r.status == "approved" for r in regs):
            raise HTTPException(409, "Some of these players are already approved")
        hi = await session.scalar(select(func.max(Player.queue_pos)).where(Player.current_tier_id == tier.id))
        pos = (hi if hi is not None else -1) + 1
        now = now_utc()
        by_id = {r.id: r for r in regs}
        for rid in ids:  # keep the order the admin ticked them in
            r = by_id[rid]
            p = Player(name=r.name, original_tier_id=tier.id, current_tier_id=tier.id, position_id=r.position_id,
                       status="queued", queue_pos=pos, note=r.description[:500], drop_count=0)
            session.add(p)
            await session.flush()
            pos += 1
            r.status, r.player_id, r.reject_reason = "approved", p.id, None
            r.reviewed_at, r.reviewed_by = now, user.id
        session.add(AuditLog(actor_user_id=user.id, action="registration_approve",
                             payload={"registration_ids": ids, "tier_id": tier.id}))
        await session.commit()
    await engine.notify_settings_changed()
    return {"approved": len(ids)}


@router.post("/registrations/{reg_id}/reject")
async def reject(reg_id: int, body: RejectIn, user: AdminUser, session: Session) -> dict:
    r = await _get(session, reg_id)
    if r.status == "approved":
        raise HTTPException(409, "Remove the player on the Players screen first")
    r.status = "rejected"
    r.reject_reason = body.reason.strip() if body.reason else None
    r.reviewed_at, r.reviewed_by = now_utc(), user.id
    session.add(AuditLog(actor_user_id=user.id, action="registration_reject", payload={"registration_id": r.id}))
    await session.commit()
    return _reg_dict(r, None)


@router.post("/registrations/{reg_id}/reopen")
async def reopen(reg_id: int, _: AdminUser, session: Session) -> dict:
    r = await _get(session, reg_id)
    if r.status != "rejected":
        raise HTTPException(409, "Only a rejected sign-up can go back to Pending")
    r.status, r.reject_reason, r.reviewed_at, r.reviewed_by = "pending", None, None, None
    await session.commit()
    return _reg_dict(r, None)


@router.delete("/registrations/{reg_id}", status_code=204)
async def delete_registration(reg_id: int, user: AdminUser, session: Session) -> None:
    r = await _get(session, reg_id)
    session.add(AuditLog(actor_user_id=user.id, action="registration_delete", payload={"registration_id": r.id}))
    await session.delete(r)
    await session.commit()


@router.post("/registrations/delete-all")
async def delete_all(body: ConfirmIn, user: AdminUser, session: Session) -> dict:
    """Erase every sign-up (names, emails, descriptions). Players and auction results stay."""
    if body.confirm != "DELETE":
        raise HTTPException(422, "Type DELETE to confirm")
    n = await session.scalar(select(func.count()).select_from(Registration)) or 0
    await session.execute(delete(Registration))
    session.add(AuditLog(actor_user_id=user.id, action="registration_delete_all", payload={"deleted": n}))
    await session.commit()
    return {"deleted": n}


@router.get("/registrations/export.csv")
async def export_registrations(_: AdminUser, session: Session) -> StreamingResponse:
    positions = {p.id: p.name for p in await load_positions(session)}
    tiers = {t.id: t.name for t in (await session.scalars(select(Tier))).all()}
    rows = (await session.execute(
        select(Registration, Player.current_tier_id)
        .outerjoin(Player, Player.id == Registration.player_id)
        .order_by(Registration.created_at, Registration.id)
    )).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["name", "email", "position", "status", "category", "description", "registered_at"])
    for r, tier_id in rows:
        w.writerow([_cell(r.name), _cell(r.email), positions.get(r.position_id), r.status, tiers.get(tier_id) or "",
                    _cell(r.description), r.created_at.isoformat() if r.created_at else ""])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="cpl-football-registrations.csv"'},
    )
