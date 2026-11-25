"""Master medicine list for pharmacists: read-only search so a pharmacy can add
a medicine to its own stock (then PUT /pharmacist/inventory/{medicine_id}).

Pharmacists cannot create medicines or change `requires_prescription`; only
admins edit the master list. No prices, stock or pharmacy names from any
pharmacy appear here.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.models import Medicine, PharmacistProfile, PharmacyInventory, User
from app.ratelimit import public_read_limit
from app.routers.catalog import MAX_SEARCH_LENGTH, like_pattern
from app.security import require_verified_pharmacist

router = APIRouter(prefix="/pharmacist/medicines", tags=["Pharmacist Inventory"])


@router.get("", dependencies=[Depends(public_read_limit)])
def search_master_list(
    search: str | None = Query(None, max_length=MAX_SEARCH_LENGTH),
    limit: int = Query(20, ge=1, le=50),
    offset: int = Query(0, ge=0, le=10_000),
    db: Session = Depends(get_db),
    user: User = Depends(require_verified_pharmacist),
):
    pharmacy_id = db.query(PharmacistProfile.pharmacy_id).filter(PharmacistProfile.user_id == user.id).scalar()
    q = db.query(Medicine).filter(Medicine.is_active.is_(True))
    term = (search or "").strip()
    if term:
        pattern = like_pattern(term)
        q = q.filter(Medicine.name.ilike(pattern, escape="\\") | Medicine.generic_name.ilike(pattern, escape="\\"))
    total = q.with_entities(func.count(Medicine.id)).scalar()
    rows = q.order_by(Medicine.name, Medicine.strength, Medicine.id).offset(offset).limit(limit).all()
    mine = {mid for (mid,) in db.query(PharmacyInventory.medicine_id).filter(
        PharmacyInventory.pharmacy_id == pharmacy_id,
        PharmacyInventory.medicine_id.in_([m.id for m in rows]))} if rows else set()
    return {"total": total, "items": [
        {"id": m.id, "name": m.name, "generic_name": m.generic_name, "strength": m.strength,
         "dosage_form": m.dosage_form, "category": m.category, "pack": m.pack,
         "requires_prescription": m.requires_prescription, "on_my_list": m.id in mine}
        for m in rows]}
