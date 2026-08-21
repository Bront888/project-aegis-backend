from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.models import Pharmacy, User
from app.schemas import PharmacyCreate, PharmacyResponse
from app.security import require_admin


router = APIRouter()

@router.post("/pharmacies",
             response_model=PharmacyResponse,
             status_code=201,
)
def create_pharmacy(
    pharmacy_data: PharmacyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    pharmacy = Pharmacy(name=pharmacy_data.name, city=pharmacy_data.city)

    db.add(pharmacy)
    db.commit()
    db.refresh(pharmacy)

    return pharmacy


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
