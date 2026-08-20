from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.models import Pharmacy


router = APIRouter()


@router.get("/pharmacies")
def pharmacies(db: Session = Depends(get_db)):
    return db.query(Pharmacy).all()


@router.get("/pharmacies/{pharmacy_id}")
def pharmacy(
    pharmacy_id: int,
    db: Session = Depends(get_db),
):
    pharmacy = (
        db.query(Pharmacy)
        .filter(Pharmacy.id == pharmacy_id)
        .first()
    )

    if pharmacy is None:
        raise HTTPException(
            status_code=404,
            detail="Pharmacy not found",
        )

    return pharmacy


@router.get("/search")
def search_pharmacies(
    city: str,
    db: Session = Depends(get_db),
):
    return (
        db.query(Pharmacy)
        .filter(Pharmacy.city.ilike(city))
        .all()
    )
