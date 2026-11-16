"""Which towns OSBRONT can deliver to (contract update #8)."""

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.locations import town_view
from app.models import Medicine, PharmacyInventory, PharmacyServiceArea, Town
from app.towns import MAX_TOWN_CHARS, normalize_town


def buyable_pharmacy_ids():
    """Pharmacies with at least one purchasable item (the catalog filter)."""
    from app import config
    from app.payouts.service import payout_ready_pharmacy_ids

    query = (
        select(PharmacyInventory.pharmacy_id)
        .join(Medicine, Medicine.id == PharmacyInventory.medicine_id)
        .where(
            Medicine.is_active.is_(True),
            PharmacyInventory.is_available.is_(True),
            PharmacyInventory.stock_quantity > 0,
        )
    )
    if config.REQUIRE_PAYOUT_ACCOUNT:
        query = query.where(PharmacyInventory.pharmacy_id.in_(payout_ready_pharmacy_ids()))
    return query


def pharmacies_serving(town: str):
    """Sub-select of pharmacy ids serving `town` (raw text, normalised here)."""
    # Over-long input can never be a stored town; match nothing.
    key = normalize_town(town) if len(town) <= MAX_TOWN_CHARS else "\x00"
    return select(PharmacyServiceArea.pharmacy_id).where(PharmacyServiceArea.town == key)


def pharmacies_serving_town_id(town_id: int):
    """Sub-select of pharmacy ids serving an active listed town."""
    return (
        select(PharmacyServiceArea.pharmacy_id)
        .join(Town, Town.id == PharmacyServiceArea.town_id)
        .where(PharmacyServiceArea.town_id == town_id, Town.active.is_(True))
    )


def covered_towns(db: Session, include_legacy: bool = True) -> list[dict]:
    """Towns with at least one buyable pharmacy. Listed towns carry id, lga and
    state; legacy free-text rows (#8) appear only while REQUIRE_TOWN_IDS is off."""
    rows = (
        db.query(PharmacyServiceArea)
        .filter(PharmacyServiceArea.pharmacy_id.in_(buyable_pharmacy_ids()))
        .order_by(PharmacyServiceArea.town, PharmacyServiceArea.id)
        .all()
    )
    out: dict = {}
    for area in rows:
        if area.town_id is not None:
            town = db.get(Town, area.town_id)
            if town is None or not town.active or ("id", town.id) in out:
                continue
            view = town_view(db, town)
            out[("id", town.id)] = {"id": town.id, "town": town.normalised_name, "display_name": town.name,
                                    "lga": view["lga"], "state": view["state"]}
        elif include_legacy and ("text", area.town) not in out:
            out[("text", area.town)] = {"id": None, "town": area.town, "display_name": area.display_name,
                                        "lga": None, "state": None}
    return sorted(out.values(), key=lambda t: (t["town"], t["id"] or 0))


def is_covered_id(db: Session, town_id: int) -> bool:
    return db.query(
        exists().where(
            PharmacyServiceArea.pharmacy_id.in_(buyable_pharmacy_ids()),
            PharmacyServiceArea.pharmacy_id.in_(pharmacies_serving_town_id(town_id)),
        )
    ).scalar()


def area_for_id(db: Session, pharmacy_id: int, town_id: int) -> PharmacyServiceArea | None:
    area = (
        db.query(PharmacyServiceArea)
        .filter(PharmacyServiceArea.pharmacy_id == pharmacy_id, PharmacyServiceArea.town_id == town_id)
        .first()
    )
    if area is None:
        return None
    town = db.get(Town, town_id)
    return area if town is not None and town.active else None


def is_covered(db: Session, town: str) -> bool:
    if not town or len(town) > MAX_TOWN_CHARS:
        return False
    key = normalize_town(town)
    return db.query(
        exists().where(
            PharmacyServiceArea.town == key,
            PharmacyServiceArea.pharmacy_id.in_(buyable_pharmacy_ids()),
        )
    ).scalar()


def area_for(db: Session, pharmacy_id: int, town: str) -> PharmacyServiceArea | None:
    if not town or len(town) > MAX_TOWN_CHARS:
        return None
    return (
        db.query(PharmacyServiceArea)
        .filter(PharmacyServiceArea.pharmacy_id == pharmacy_id,
                PharmacyServiceArea.town == normalize_town(town))
        .first()
    )


def any_open_serving(db: Session, town_id: int) -> bool:
    from app.models import Pharmacy
    from app.opening import open_now_filter
    return db.query(
        exists().where(
            Pharmacy.id.in_(pharmacies_serving_town_id(town_id)),
            Pharmacy.id.in_(buyable_pharmacy_ids()),
            open_now_filter(),
        )
    ).scalar()
