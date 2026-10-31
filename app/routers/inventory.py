"""Pharmacist inventory. The pharmacy always comes from the verified profile,
never from request input, so one pharmacy cannot touch another's stock."""

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.catalog_schemas import InventoryItem, InventoryUpdate
from app.dependencies import get_db
from app.models import Medicine, PharmacistProfile, PharmacyInventory, User
from app.security import require_verified_pharmacist

router = APIRouter(prefix="/pharmacist/inventory", tags=["Pharmacist Inventory"])


def _pharmacy_id(db: Session, user: User) -> int:
    profile = db.query(PharmacistProfile).filter(PharmacistProfile.user_id == user.id).one()
    return profile.pharmacy_id


def _item(inv: PharmacyInventory, medicine: Medicine) -> InventoryItem:
    return InventoryItem(
        medicine_id=medicine.id,
        name=medicine.name,
        strength=medicine.strength,
        dosage_form=medicine.dosage_form,
        requires_prescription=medicine.requires_prescription,
        price_kobo=inv.price_kobo,
        stock_quantity=inv.stock_quantity,
        is_available=inv.is_available,
    )


@router.get("", response_model=list[InventoryItem])
def list_inventory(
    db: Session = Depends(get_db),
    user: User = Depends(require_verified_pharmacist),
):
    rows = (
        db.query(PharmacyInventory, Medicine)
        .join(Medicine, Medicine.id == PharmacyInventory.medicine_id)
        .filter(PharmacyInventory.pharmacy_id == _pharmacy_id(db, user))
        .order_by(Medicine.name, Medicine.id)
        .all()
    )
    return [_item(inv, m) for inv, m in rows]


@router.put("/{medicine_id}", response_model=InventoryItem)
def upsert_inventory(
    medicine_id: int,
    payload: InventoryUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_verified_pharmacist),
):
    medicine = (
        db.query(Medicine)
        .filter(Medicine.id == medicine_id, Medicine.is_active.is_(True))
        .first()
    )
    if medicine is None:
        raise HTTPException(404, "Medicine not found")

    pharmacy_id = _pharmacy_id(db, user)
    inv = (
        db.query(PharmacyInventory)
        .filter(
            PharmacyInventory.pharmacy_id == pharmacy_id,
            PharmacyInventory.medicine_id == medicine_id,
        )
        .first()
    )
    if inv is None:
        inv = PharmacyInventory(pharmacy_id=pharmacy_id, medicine_id=medicine_id)
        db.add(inv)
    inv.price_kobo = payload.price_kobo
    inv.stock_quantity = payload.stock_quantity
    inv.is_available = payload.is_available
    db.commit()
    db.refresh(inv)
    return _item(inv, medicine)


@router.delete("/{medicine_id}", status_code=204)
def delete_inventory(
    medicine_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_verified_pharmacist),
):
    inv = (
        db.query(PharmacyInventory)
        .filter(
            PharmacyInventory.pharmacy_id == _pharmacy_id(db, user),
            PharmacyInventory.medicine_id == medicine_id,
        )
        .first()
    )
    if inv is None:
        raise HTTPException(404, "Inventory item not found")
    db.delete(inv)
    db.commit()
    return Response(status_code=204)
