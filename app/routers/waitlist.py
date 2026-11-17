"""Waiting list "Tell me when you arrive" (#8 section 2, owner additions 17 Nov).

Public: POST /coverage/waitlist. Admin: counts per town and role, an
owner-only contact export (audited) and removal on request (audited).
"""

import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import config, waitlist as wl
from app.audit import client_ip, log_admin_action
from app.dependencies import get_db
from app.locations import CHAIN_ERROR, resolve_chain
from app.models import Lga, State, Town, User, WaitlistEntry
from app.security import require_admin
from app.totp import decrypt_secret
from app.towns import clean_display_name, search_key

router = APIRouter(tags=["Waiting list"])

MAX_BODY = 4096
NAME_RULE = "Use 2 to 80 letters, digits, spaces or - . '"
BAD_REQUEST = "Check the form and try again"
_FIELDS = {"state_id", "lga_id", "town_id", "town_name", "role", "contact", "consent", "bot_token"}


def _int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else None


@router.post("/coverage/waitlist", status_code=204)
async def join_waitlist(request: Request, db: Session = Depends(get_db)):
    """Parsed by hand: FastAPI's default 422 echoes the input, and the input
    may hold a phone number or email. Every reply is a fixed text."""
    ip = client_ip(request)
    wl.throttle(ip)
    raw = await request.body()
    if len(raw) > MAX_BODY:
        raise HTTPException(413, BAD_REQUEST)
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(422, BAD_REQUEST)
    if not isinstance(body, dict) or set(body) - _FIELDS:
        raise HTTPException(422, BAD_REQUEST)

    state_id, lga_id = _int(body.get("state_id")), _int(body.get("lga_id"))
    town_id, town_name = body.get("town_id"), body.get("town_name")
    role, contact, consent = body.get("role"), body.get("contact"), body.get("consent", False)
    token = body.get("bot_token")
    if (role is not None and role not in wl.ROLES) or not isinstance(consent, bool) \
            or (token is not None and not isinstance(token, str)) \
            or (contact is not None and not isinstance(contact, str)):
        raise HTTPException(422, BAD_REQUEST)

    # Place: a listed town (all three ids) or "My town isn't listed" (state, LGA, name).
    if town_id is not None and town_name is not None:
        raise HTTPException(422, BAD_REQUEST)
    if town_id is not None:
        state, lga, town = resolve_chain(db, state_id, lga_id, town_id)
        typed, place_key = None, f"t:{town.id}"
    else:
        if not isinstance(town_name, str) or len(town_name) > 200:
            raise HTTPException(422, NAME_RULE if town_name is not None else CHAIN_ERROR)
        lga = db.get(Lga, lga_id) if lga_id else None
        if lga is None or state_id is None or lga.state_id != state_id:
            raise HTTPException(422, CHAIN_ERROR)
        typed = clean_display_name(town_name)
        if typed is None:
            raise HTTPException(422, NAME_RULE)
        state, town, place_key = db.get(State, state_id), None, f"n:{lga.id}:{search_key(typed)}"[:120]

    # A phone number or email is required (owner, 17 Nov), and so is consent.
    if not isinstance(contact, str) or not contact.strip():
        raise HTTPException(422, wl.CONTACT_ERROR)
    contact_type, value = wl.normalise_contact(contact)
    if consent is not True:
        raise HTTPException(422, wl.CONSENT_ERROR)
    contact_fp = wl.contact_fingerprint(value)
    contact_enc = wl.encrypt_contact(value)

    wl.check_bot(token, ip)

    wl.purge_expired(db)
    if db.query(WaitlistEntry.id).filter(
            WaitlistEntry.place_key == place_key, WaitlistEntry.contact_fp == contact_fp).first():
        db.commit()
        return Response(status_code=204)  # duplicate: ignored, same reply
    db.add(WaitlistEntry(state_id=state.id, lga_id=lga.id, town_id=town.id if town else None,
                         typed_town=typed, place_key=place_key, role=role,
                         contact_type=contact_type, contact_enc=contact_enc, contact_fp=contact_fp))
    try:
        db.commit()
    except IntegrityError:  # a racing duplicate
        db.rollback()
    return Response(status_code=204)


# ---- admin ----

def _place(db: Session, cache: dict, e) -> dict:
    key = (e.town_id, e.lga_id)
    if key not in cache:
        lga = db.get(Lga, e.lga_id)
        state = db.get(State, lga.state_id)
        town = db.get(Town, e.town_id) if e.town_id else None
        cache[key] = {"town_id": town.id if town else None, "lga": {"id": lga.id, "name": lga.name},
                      "state": {"id": state.id, "name": state.name}, "_town": town.name if town else None}
    out = dict(cache[key])
    out["town"] = out.pop("_town") or e.typed_town
    out["listed"] = e.town_id is not None
    return out


@router.get("/admin/waitlist/demand")
def demand(role: str | None = Query(None), limit: int = Query(50, ge=1, le=200),
           db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """Counts only. No contacts."""
    if role is not None and role not in (*wl.ROLES, "none"):
        raise HTTPException(422, "role must be patient, pharmacy, rider or none")
    q = db.query(WaitlistEntry.place_key, WaitlistEntry.role,
                 func.min(WaitlistEntry.town_id).label("town_id"), func.min(WaitlistEntry.lga_id).label("lga_id"),
                 func.min(WaitlistEntry.typed_town).label("typed_town"),
                 func.count(WaitlistEntry.id).label("requests"),
                 func.count(WaitlistEntry.contact_fp).label("with_contact"))
    if role == "none":
        q = q.filter(WaitlistEntry.role.is_(None))
    elif role:
        q = q.filter(WaitlistEntry.role == role)
    rows = (q.group_by(WaitlistEntry.place_key, WaitlistEntry.role)
            .order_by(func.count(WaitlistEntry.id).desc(), WaitlistEntry.place_key).limit(limit).all())
    cache: dict = {}
    total = db.query(func.count(WaitlistEntry.id)).scalar()
    return {"total": total, "items": [
        {**_place(db, cache, r), "role": r.role, "requests": r.requests, "with_contact": r.with_contact}
        for r in rows]}


def _require_owner(admin: User) -> None:
    if (admin.email or "").lower() not in config.OWNER_ADMIN_EMAILS:
        raise HTTPException(403, "Only the owner can export the waiting list")


@router.get("/admin/waitlist/export")
def export(request: Request, response: Response,
           town_id: int | None = Query(None, ge=1), lga_id: int | None = Query(None, ge=1),
           role: str | None = Query(None),
           db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """Owner only. Contacts for launch-day messages. Every export is audited
    (filters and count, never the contacts)."""
    _require_owner(admin)
    if role is not None and role not in wl.ROLES:
        raise HTTPException(422, "role must be patient, pharmacy or rider")
    q = db.query(WaitlistEntry).filter(WaitlistEntry.contact_enc.isnot(None))
    if town_id:
        q = q.filter(WaitlistEntry.town_id == town_id)
    if lga_id:
        q = q.filter(WaitlistEntry.lga_id == lga_id)
    if role:
        q = q.filter(WaitlistEntry.role == role)
    rows = q.order_by(WaitlistEntry.id).limit(5000).all()
    cache: dict = {}
    items = []
    for e in rows:
        try:
            contact = decrypt_secret(e.contact_enc)
        except ValueError:
            continue
        p = _place(db, cache, e)
        items.append({"town": p["town"], "listed": p["listed"], "lga": p["lga"]["name"],
                      "state": p["state"]["name"], "role": e.role, "contact_type": e.contact_type,
                      "contact": contact, "joined_at": e.created_at})
    log_admin_action(db, admin, "waitlist.export", target_type="waitlist",
                     summary=f"Exported {len(items)} waiting-list contacts",
                     details={"town_id": town_id, "lga_id": lga_id, "role": role, "count": len(items)},
                     request=request)
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"count": len(items), "items": items}


@router.post("/admin/waitlist/remove")
async def remove(request: Request, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """Erases a phone number or email from every town (someone replied STOP)."""
    raw = await request.body()
    try:
        body = json.loads(raw) if len(raw) <= 1024 else None
    except (ValueError, UnicodeDecodeError):
        body = None
    if not isinstance(body, dict) or not isinstance(body.get("contact"), str):
        raise HTTPException(422, wl.CONTACT_ERROR)
    _, value = wl.normalise_contact(body["contact"])
    fp = wl.contact_fingerprint(value)
    # The town still counts as demand; only the contact is erased.
    removed = (db.query(WaitlistEntry).filter(WaitlistEntry.contact_fp == fp)
               .update({"contact_enc": None, "contact_fp": None, "contact_type": None},
                       synchronize_session=False))
    log_admin_action(db, admin, "waitlist.remove", target_type="waitlist",
                     summary=f"Erased a contact from {removed} waiting-list entries",
                     details={"removed": removed}, request=request)
    db.commit()
    return {"removed": removed}
