"""Which towns OSBRONT can deliver to (contract update #8)."""

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.models import Medicine, PharmacyInventory, PharmacyServiceArea
from app.towns import MAX_TOWN_CHARS, normalize_town


def buyable_pharmacy_ids():
    """Pharmacies with at least one purchasable item (the catalog filter)."""
    return (
        select(PharmacyInventory.pharmacy_id)
        .join(Medicine, Medicine.id == PharmacyInventory.medicine_id)
        .where(
            Medicine.is_active.is_(True),
            PharmacyInventory.is_available.is_(True),
            PharmacyInventory.stock_quantity > 0,
        )
    )


def pharmacies_serving(town: str):
    """Sub-select of pharmacy ids serving `town` (raw text, normalised here)."""
    # Over-long input can never be a stored town; match nothing.
    key = normalize_town(town) if len(town) <= MAX_TOWN_CHARS else "\x00"
    return select(PharmacyServiceArea.pharmacy_id).where(PharmacyServiceArea.town == key)


def covered_towns(db: Session) -> list[dict]:
    rows = (
        db.query(PharmacyServiceArea.town, PharmacyServiceArea.display_name)
        .filter(PharmacyServiceArea.pharmacy_id.in_(buyable_pharmacy_ids()))
        .order_by(PharmacyServiceArea.town, PharmacyServiceArea.id)
        .all()
    )
    seen: dict[str, str] = {}
    for town, display in rows:
        seen.setdefault(town, display)
    return [{"town": t, "display_name": d} for t, d in seen.items()]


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
