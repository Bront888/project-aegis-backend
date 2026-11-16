"""Pharmacy open/closed toggle (pharmacist) and admin override."""

import re
import time as _time
from collections import defaultdict, deque
from datetime import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, field_validator
from sqlalchemy.orm import Session

from app import opening
from app.audit import log_admin_action
from app.dependencies import get_db
from app.models import PharmacistProfile, Pharmacy, PharmacyOpenEvent, User
from app.security import require_admin, require_verified_pharmacist

router = APIRouter(tags=["Pharmacy Opening"])
MAX_CHANGES_PER_HOUR = 20
_hits: dict[int, deque] = defaultdict(deque)
HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class OpenIn(BaseModel):
    open: bool


class HoursIn(BaseModel):
    auto_close_time: str | None  # "HH:MM" Lagos time, or null for no auto-close

    @field_validator("auto_close_time")
    @classmethod
    def _hhmm(cls, v):
        if v is not None and not HHMM.match(v):
            raise ValueError("auto_close_time must be HH:MM (24-hour)")
        return v


class OpenState(BaseModel):
    pharmacy_id: int
    is_open: bool
    open_until: object | None
    auto_close_time: str | None
    open_changed_at: object | None


def _throttle(user_id: int) -> None:
    now = _time.monotonic()
    hits = _hits[user_id]
    while hits and now - hits[0] > 3600:
        hits.popleft()
    if len(hits) >= MAX_CHANGES_PER_HOUR:
        raise HTTPException(429, "Too many changes, try again later")
    hits.append(now)


def reset_throttle() -> None:
    _hits.clear()


def _own_pharmacy(db: Session, user: User) -> Pharmacy:
    profile = db.query(PharmacistProfile).filter(PharmacistProfile.user_id == user.id).first()
    pharmacy = db.get(Pharmacy, profile.pharmacy_id) if profile else None
    if pharmacy is None:
        raise HTTPException(404, "Pharmacy not found")
    return pharmacy


def _to_time(value: str | None) -> time | None:
    return None if value is None else time(int(value[:2]), int(value[3:]))


def _event(db, pharmacy, user, action):
    db.add(PharmacyOpenEvent(pharmacy_id=pharmacy.id, actor_id=user.id, actor_role=user.role,
                             action=action, auto_close_time=pharmacy.auto_close_time))


@router.get("/pharmacist/pharmacy/open", response_model=OpenState)
def get_open(db: Session = Depends(get_db), user: User = Depends(require_verified_pharmacist)):
    return opening.view(_own_pharmacy(db, user))


@router.put("/pharmacist/pharmacy/open", response_model=OpenState)
def put_open(payload: OpenIn, db: Session = Depends(get_db), user: User = Depends(require_verified_pharmacist)):
    """The pharmacy comes from the pharmacist's profile, never the request.
    Existing orders are not affected by closing."""
    pharmacy = _own_pharmacy(db, user)
    _throttle(user.id)
    opening.set_open(pharmacy, payload.open)
    _event(db, pharmacy, user, "open" if payload.open else "close")
    db.commit()
    return opening.view(pharmacy)


@router.put("/pharmacist/pharmacy/hours", response_model=OpenState)
def put_hours(payload: HoursIn, db: Session = Depends(get_db), user: User = Depends(require_verified_pharmacist)):
    pharmacy = _own_pharmacy(db, user)
    _throttle(user.id)
    pharmacy.auto_close_time = _to_time(payload.auto_close_time)
    if opening.is_open(pharmacy):
        pharmacy.open_until = opening.next_close(pharmacy.auto_close_time)
    _event(db, pharmacy, user, "hours")
    db.commit()
    return opening.view(pharmacy)


@router.put("/admin/pharmacies/{pharmacy_id}/open", response_model=OpenState)
def admin_put_open(pharmacy_id: int, payload: OpenIn, request: Request, db: Session = Depends(get_db),
                   admin: User = Depends(require_admin)):
    pharmacy = db.get(Pharmacy, pharmacy_id)
    if pharmacy is None:
        raise HTTPException(404, "Pharmacy not found")
    before = opening.is_open(pharmacy)
    opening.set_open(pharmacy, payload.open)
    _event(db, pharmacy, admin, "open" if payload.open else "close")
    log_admin_action(db, admin, "pharmacy.open.update", target_type="pharmacy", target_id=pharmacy.id,
                     summary="Opened" if payload.open else "Closed",
                     details={"old_open": before, "new_open": payload.open}, request=request)
    db.commit()
    return opening.view(pharmacy)


@router.put("/admin/pharmacies/{pharmacy_id}/hours", response_model=OpenState)
def admin_put_hours(pharmacy_id: int, payload: HoursIn, request: Request, db: Session = Depends(get_db),
                    admin: User = Depends(require_admin)):
    pharmacy = db.get(Pharmacy, pharmacy_id)
    if pharmacy is None:
        raise HTTPException(404, "Pharmacy not found")
    before = pharmacy.auto_close_time.strftime("%H:%M") if pharmacy.auto_close_time else None
    pharmacy.auto_close_time = _to_time(payload.auto_close_time)
    if opening.is_open(pharmacy):
        pharmacy.open_until = opening.next_close(pharmacy.auto_close_time)
    _event(db, pharmacy, admin, "hours")
    log_admin_action(db, admin, "pharmacy.hours.update", target_type="pharmacy", target_id=pharmacy.id,
                     summary="Auto-close time changed",
                     details={"old_auto_close": before, "new_auto_close": payload.auto_close_time}, request=request)
    db.commit()
    return opening.view(pharmacy)
