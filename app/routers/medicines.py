from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.models import User
from app.schemas import MedicineCreate, MedicineResponse
from app import crud
from app.security import get_current_active_user, require_admin


router = APIRouter()


@router.post("/medicines", response_model=MedicineResponse, status_code=201)
def create_medicine(
    medicine: MedicineCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    result = crud.create_medicine(
        db=db,
        name=medicine.name,
        unit_price=medicine.unit_price,
    )

    if result == "medicine_exists":
        raise HTTPException(status_code=409, detail="Medicine already exists")
    if result == "invalid_price":
        raise HTTPException(status_code=400, detail="Medicine price must be greater than zero and have at most two decimal places")

    return result


@router.get("/medicines", response_model=list[MedicineResponse])
def list_medicines(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return crud.list_medicines(db)
