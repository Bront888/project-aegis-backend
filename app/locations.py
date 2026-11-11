"""State -> LGA -> Town (contract update #10).

Location data comes only from the committed files in app/data/locations
(built offline by scripts/locations). Nothing here calls a map service.
"""

import json
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import Lga, Pharmacy, PharmacyServiceArea, State, Town
from app.towns import normalize_town, search_key

DATA_DIR = Path(__file__).resolve().parent / "data" / "locations"
CHAIN_ERROR = "Choose your state, LGA and town from the list"


def read_data(name: str) -> list[dict]:
    path = DATA_DIR / name
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_reference_data(db: Session, include_towns: bool = True) -> dict:
    """Insert any states, LGAs and towns from the data files that are missing.
    Never changes or removes existing rows (admin renames and hides stay)."""
    counts = {"states": 0, "lgas": 0, "towns": 0}
    have = {r[0] for r in db.query(State.id).all()}
    for row in read_data("ng_states.json"):
        if row["id"] not in have:
            db.add(State(id=row["id"], name=row["name"]))
            counts["states"] += 1
    db.flush()
    have = {r[0] for r in db.query(Lga.id).all()}
    for row in read_data("ng_lgas.json"):
        if row["id"] not in have:
            db.add(Lga(id=row["id"], state_id=row["state_id"], name=row["name"]))
            counts["lgas"] += 1
    db.flush()
    if include_towns:
        have = {r[0] for r in db.query(Town.id).all()}
        for row in read_data("ng_towns.json"):
            if row["id"] not in have:
                db.add(Town(id=row["id"], lga_id=row["lga_id"], name=row["name"],
                            normalised_name=normalize_town(row["name"]), search_name=search_key(row["name"]),
                            source="osm", active=True,
                            lat=row.get("lat"), lng=row.get("lng")))
                counts["towns"] += 1
        db.flush()
    return counts


def resolve_chain(db: Session, state_id, lga_id, town_id, *, require_active: bool = True):
    """All three ids must exist and nest. Any problem: the same 422."""
    if not all(isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in (state_id, lga_id, town_id)):
        raise HTTPException(422, CHAIN_ERROR)
    town = db.get(Town, town_id)
    if town is None or town.lga_id != lga_id or (require_active and not town.active):
        raise HTTPException(422, CHAIN_ERROR)
    lga = db.get(Lga, lga_id)
    if lga is None or lga.state_id != state_id:
        raise HTTPException(422, CHAIN_ERROR)
    state = db.get(State, state_id)
    if state is None:
        raise HTTPException(422, CHAIN_ERROR)
    return state, lga, town


def town_view(db: Session, town: Town) -> dict:
    lga = db.get(Lga, town.lga_id)
    state = db.get(State, lga.state_id)
    return {"id": town.id, "name": town.name,
            "lga": {"id": lga.id, "name": lga.name},
            "state": {"id": state.id, "name": state.name}}


def location_of(db: Session, holder) -> dict | None:
    """{state, lga, town} for a user or pharmacy, or None."""
    if not getattr(holder, "town_id", None):
        return None
    town = db.get(Town, holder.town_id)
    return town_view(db, town) if town else None


# ---------- migration report and exact matching (never guesses) ----------

def _candidates(db: Session, text: str, state_id: int | None) -> list[Town]:
    q = db.query(Town).filter(Town.normalised_name == normalize_town(text), Town.active.is_(True))
    if state_id:
        q = q.join(Lga, Lga.id == Town.lga_id).filter(Lga.state_id == state_id)
    return q.order_by(Town.id).limit(11).all()


def match_existing(db: Session) -> dict:
    """Give legacy rows a town id ONLY when exactly one active town has that
    exact (normalised) name, inside the pharmacy's state when it is known."""
    matched = {"service_areas": 0, "pharmacies": 0}
    for area in db.query(PharmacyServiceArea).filter(PharmacyServiceArea.town_id.is_(None)).all():
        pharmacy = db.get(Pharmacy, area.pharmacy_id)
        hits = _candidates(db, area.town, pharmacy.state_id if pharmacy else None)
        if len(hits) == 1:
            clash = db.query(PharmacyServiceArea).filter(
                PharmacyServiceArea.pharmacy_id == area.pharmacy_id,
                PharmacyServiceArea.town_id == hits[0].id).first()
            if clash is None:
                area.town_id = hits[0].id
                matched["service_areas"] += 1
    for pharmacy in db.query(Pharmacy).filter(Pharmacy.town_id.is_(None)).all():
        hits = _candidates(db, pharmacy.city or "", pharmacy.state_id)
        if len(hits) == 1:
            town = hits[0]
            lga = db.get(Lga, town.lga_id)
            pharmacy.town_id, pharmacy.lga_id, pharmacy.state_id = town.id, lga.id, lga.state_id
            matched["pharmacies"] += 1
    db.flush()
    return matched


def migration_report(db: Session) -> dict:
    def entry(kind_text, state_id):
        hits = _candidates(db, kind_text, state_id)
        reason = "no_match" if not hits else "ambiguous"
        return reason, [town_view(db, t) for t in hits[:10]]

    areas = []
    for area in (db.query(PharmacyServiceArea).filter(PharmacyServiceArea.town_id.is_(None))
                 .order_by(PharmacyServiceArea.pharmacy_id, PharmacyServiceArea.town).all()):
        pharmacy = db.get(Pharmacy, area.pharmacy_id)
        reason, cands = entry(area.town, pharmacy.state_id if pharmacy else None)
        areas.append({"pharmacy_id": area.pharmacy_id, "pharmacy_name": pharmacy.name if pharmacy else None,
                      "town_text": area.display_name, "reason": reason, "candidates": cands})
    pharmacies = []
    for pharmacy in db.query(Pharmacy).filter(Pharmacy.town_id.is_(None)).order_by(Pharmacy.id).all():
        reason, cands = entry(pharmacy.city or "", pharmacy.state_id)
        pharmacies.append({"pharmacy_id": pharmacy.id, "pharmacy_name": pharmacy.name,
                           "city_text": pharmacy.city, "reason": reason, "candidates": cands})
    return {"service_areas": areas, "pharmacies": pharmacies}


def picked_location(db: Session, payload, *, required: bool):
    """Read state_id/lga_id/town_id from a request body.
    None of them sent: None (or 422 when `required`). Some or all sent: all
    three must be present and nest, else the same 422."""
    ids = (getattr(payload, "state_id", None), getattr(payload, "lga_id", None), getattr(payload, "town_id", None))
    if all(v is None for v in ids):
        if required:
            raise HTTPException(422, CHAIN_ERROR)
        return None
    return resolve_chain(db, *ids)


def set_location(holder, chain) -> None:
    state, lga, town = chain
    holder.state_id, holder.lga_id, holder.town_id = state.id, lga.id, town.id
