"""Public location lists (contract update #10). Names and ids only."""

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.locations import town_view
from app.models import Lga, State, Town
from app.ratelimit import public_read_limit
from app.towns import search_key

router = APIRouter(prefix="/locations", tags=["Locations"], dependencies=[Depends(public_read_limit)])

_CACHE = "public, max-age=3600"
MAX_SEARCH = 40


class Item(BaseModel):
    id: int
    name: str


class Ref(BaseModel):
    id: int
    name: str


class TownDetail(BaseModel):
    id: int
    name: str
    lga: Ref
    state: Ref


@router.get("/states", response_model=list[Item])
def states(response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = _CACHE
    return [{"id": s.id, "name": s.name} for s in db.query(State).order_by(State.name).all()]


@router.get("/states/{state_id}/lgas", response_model=list[Item])
def lgas(state_id: int, response: Response, db: Session = Depends(get_db)):
    if db.get(State, state_id) is None:
        raise HTTPException(404, "State not found")
    response.headers["Cache-Control"] = _CACHE
    rows = db.query(Lga).filter(Lga.state_id == state_id).order_by(Lga.name).all()
    return [{"id": l.id, "name": l.name} for l in rows]


@router.get("/lgas/{lga_id}/towns", response_model=list[Item])
def towns(
    lga_id: int,
    response: Response,
    search: str | None = Query(None),
    db: Session = Depends(get_db),
):
    if db.get(Lga, lga_id) is None:
        raise HTTPException(404, "LGA not found")
    if search is not None and len(search) > MAX_SEARCH:
        raise HTTPException(422, f"search must be at most {MAX_SEARCH} characters")
    q = db.query(Town).filter(Town.lga_id == lga_id, Town.active.is_(True))
    if search:
        needle = search_key(search)
        # Compared as data: escape LIKE wildcards so they match literally.
        needle = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        q = q.filter(Town.search_name.like(f"%{needle}%", escape="\\"))
    else:
        response.headers["Cache-Control"] = _CACHE
    return [{"id": t.id, "name": t.name} for t in q.order_by(Town.normalised_name).limit(500).all()]


@router.get("/towns/{town_id}", response_model=TownDetail)
def town(town_id: int, response: Response, db: Session = Depends(get_db)):
    t = db.get(Town, town_id)
    if t is None or not t.active:
        raise HTTPException(404, "Town not found")
    response.headers["Cache-Control"] = _CACHE
    return town_view(db, t)




# ---------- Nearest town (from the phone's location) ----------
# The coordinates are used for this one lookup only: never stored, never
# logged (the access-log line is redacted in app.main), never cached.

import math as _math

NG_LAT = (4.0, 14.0)  # Nigeria's bounding box, slightly padded
NG_LNG = (2.5, 14.8)
NEAREST_KM = 50.0
_KM_PER_DEG = 111.32
OUTSIDE = "Location is outside Nigeria"


def _coord(raw: str | None, lo: float, hi: float) -> float:
    try:
        v = float(raw) if raw is not None and len(raw) <= 20 else None
    except ValueError:
        v = None
    if v is None or not _math.isfinite(v) or not lo <= v <= hi:
        raise HTTPException(422, OUTSIDE)
    return v


def _km(lat1, lng1, lat2, lng2) -> float:
    p1, p2 = _math.radians(lat1), _math.radians(lat2)
    a = _math.sin((p2 - p1) / 2) ** 2 + _math.cos(p1) * _math.cos(p2) * _math.sin(_math.radians(lng2 - lng1) / 2) ** 2
    return 2 * 6371.0 * _math.asin(min(1.0, _math.sqrt(a)))


@router.get("/nearest-town", response_model=TownDetail)
def nearest_town(response: Response, lat: str | None = Query(None), lng: str | None = Query(None),
                 db: Session = Depends(get_db)):
    """Nearest active town within about 50 km, else 404. Values are parsed by
    hand so a bad value never comes back in the error."""
    response.headers["Cache-Control"] = "private, no-store"
    la, ln = _coord(lat, *NG_LAT), _coord(lng, *NG_LNG)
    dlat = NEAREST_KM / _KM_PER_DEG
    dlng = NEAREST_KM / (_KM_PER_DEG * _math.cos(_math.radians(la)))
    rows = (db.query(Town.id, Town.lat, Town.lng)
            .filter(Town.active.is_(True), Town.lat.between(la - dlat, la + dlat),
                    Town.lng.between(ln - dlng, ln + dlng))
            .all())
    best = min(((_km(la, ln, r.lat, r.lng), r.id) for r in rows), default=None)
    if best is None or best[0] > NEAREST_KM:
        raise HTTPException(404, "No town near you yet")
    return town_view(db, db.get(Town, best[1]))

# ---------- "My town isn't listed" (pharmacist or courier applicants) ----------

import time as _time
from collections import defaultdict as _dd, deque as _dq

from app.models import TownRequest, User
from app.security import get_current_active_user
from app.towns import clean_display_name

_req_hits: dict[int, _dq] = _dd(_dq)
MAX_TOWN_REQUESTS_PER_DAY = 5


class TownRequestIn(BaseModel):
    lga_id: int
    name: str


class TownRequestOut(BaseModel):
    id: int
    lga: Ref
    name: str
    status: str


@router.post("/town-requests", response_model=TownRequestOut, status_code=201)
def request_town(payload: TownRequestIn, db: Session = Depends(get_db),
                 user: User = Depends(get_current_active_user)):
    if user.role not in ("pharmacist", "courier"):
        raise HTTPException(403, "Insufficient permissions")
    lga = db.get(Lga, payload.lga_id)
    if lga is None:
        raise HTTPException(422, "Choose the LGA from the list")
    name = clean_display_name(payload.name)
    if name is None:
        raise HTTPException(422, "Use 2 to 80 letters, digits, spaces or - . '")
    now = _time.monotonic()
    hits = _req_hits[user.id]
    while hits and now - hits[0] > 86400:
        hits.popleft()
    if len(hits) >= MAX_TOWN_REQUESTS_PER_DAY:
        raise HTTPException(429, "Too many requests, try again later")
    hits.append(now)
    existing = (db.query(TownRequest)
                .filter(TownRequest.user_id == user.id, TownRequest.lga_id == lga.id,
                        TownRequest.name == name, TownRequest.status == "pending").first())
    req = existing or TownRequest(user_id=user.id, lga_id=lga.id, name=name, status="pending")
    if existing is None:
        db.add(req)
        db.commit()
    return {"id": req.id, "lga": {"id": lga.id, "name": lga.name}, "name": req.name, "status": req.status}


@router.get("/town-requests/mine", response_model=list[TownRequestOut])
def my_town_requests(db: Session = Depends(get_db), user: User = Depends(get_current_active_user)):
    rows = db.query(TownRequest).filter(TownRequest.user_id == user.id).order_by(TownRequest.id.desc()).limit(20).all()
    out = []
    for r in rows:
        lga = db.get(Lga, r.lga_id)
        out.append({"id": r.id, "lga": {"id": lga.id, "name": lga.name}, "name": r.name, "status": r.status})
    return out


def reset_town_request_limit() -> None:
    _req_hits.clear()
