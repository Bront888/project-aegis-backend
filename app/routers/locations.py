"""Public location lists (contract update #10). Names and ids only."""

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.locations import town_view
from app.models import Lga, State, Town
from app.ratelimit import public_read_limit
from app.towns import normalize_town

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
        needle = normalize_town(search)
        # Compared as data: escape LIKE wildcards so they match literally.
        needle = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        q = q.filter(Town.normalised_name.like(f"%{needle}%", escape="\\"))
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
