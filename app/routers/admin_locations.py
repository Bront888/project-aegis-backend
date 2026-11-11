"""Admin: add, rename or hide towns; the #10 migration report. All writes audited."""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.audit import log_admin_action
from app.dependencies import get_db
from app.locations import match_existing, migration_report, town_view
from app.models import Lga, Town, User
from app.security import require_admin
from app.towns import clean_display_name, normalize_town, search_key

router = APIRouter(prefix="/admin/locations", tags=["Admin Locations"])

NAME_RULE = "Use 2 to 80 letters, digits, spaces or - . '"


class TownCreate(BaseModel):
    lga_id: int
    name: str


class TownUpdate(BaseModel):
    name: str | None = None
    active: bool | None = None


class Ref(BaseModel):
    id: int
    name: str


class AdminTown(BaseModel):
    id: int
    name: str
    lga: Ref
    state: Ref
    source: str
    active: bool


def _admin_view(db, town: Town) -> dict:
    return {**town_view(db, town), "source": town.source, "active": town.active}


def _clash(db, lga_id: int, normalised: str, exclude_id: int | None = None) -> bool:
    q = db.query(Town).filter(Town.lga_id == lga_id, Town.normalised_name == normalised)
    if exclude_id is not None:
        q = q.filter(Town.id != exclude_id)
    return q.first() is not None


@router.post("/towns", response_model=AdminTown, status_code=201)
def create_town(payload: TownCreate, request: Request, db: Session = Depends(get_db),
                admin: User = Depends(require_admin)):
    if db.get(Lga, payload.lga_id) is None:
        raise HTTPException(422, "Choose the LGA from the list")
    name = clean_display_name(payload.name)
    if name is None:
        raise HTTPException(422, NAME_RULE)
    if _clash(db, payload.lga_id, normalize_town(name)):
        raise HTTPException(409, "This town already exists in that LGA")
    town = Town(lga_id=payload.lga_id, name=name, normalised_name=normalize_town(name),
                search_name=search_key(name), source="admin", active=True)
    db.add(town)
    db.flush()
    log_admin_action(db, admin, "location.town.create", target_type="town", target_id=town.id,
                     summary=f"Added town {name}", details={"lga_id": payload.lga_id, "name": name},
                     request=request)
    db.commit()
    return _admin_view(db, town)


@router.put("/towns/{town_id}", response_model=AdminTown)
def update_town(town_id: int, payload: TownUpdate, request: Request, db: Session = Depends(get_db),
                admin: User = Depends(require_admin)):
    """Rename or hide. Existing orders and users keep what they stored."""
    town = db.get(Town, town_id)
    if town is None:
        raise HTTPException(404, "Town not found")
    before = {"name": town.name, "active": town.active}
    if payload.name is not None:
        name = clean_display_name(payload.name)
        if name is None:
            raise HTTPException(422, NAME_RULE)
        if _clash(db, town.lga_id, normalize_town(name), exclude_id=town.id):
            raise HTTPException(409, "This town already exists in that LGA")
        town.name, town.normalised_name, town.search_name = name, normalize_town(name), search_key(name)
    if payload.active is not None:
        town.active = payload.active
    db.flush()
    after = {"name": town.name, "active": town.active}
    log_admin_action(db, admin, "location.town.update", target_type="town", target_id=town.id,
                     summary=f"Updated town {town.name}",
                     details={"old_name": before["name"], "new_name": after["name"],
                              "old_active": before["active"], "new_active": after["active"]},
                     request=request)
    db.commit()
    return _admin_view(db, town)


@router.get("/migration-report")
def get_migration_report(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """Free-text towns from #8 that still have no town id, with possible towns
    to choose from. Nothing is linked automatically unless the name matches
    exactly one town."""
    return migration_report(db)


@router.post("/auto-match")
def run_auto_match(request: Request, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    matched = match_existing(db)
    log_admin_action(db, admin, "location.auto_match", target_type="locations", target_id=None,
                     summary="Linked exact unique town matches", details=matched, request=request)
    db.commit()
    return matched
