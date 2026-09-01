from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.schemas import PrescriptionCreate, PrescriptionResponse
from app import crud
from app.models import User
from app.security import require_patient


router = APIRouter()


@router.post(
    "/prescriptions",
    response_model=PrescriptionResponse,
    status_code=201,
)
def create_prescription(
    prescription: PrescriptionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_patient),
):
    result = crud.create_prescription(
        db=db,
        prescription_data=prescription,
        current_user=current_user,
    )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found",
        )

    if result == "prescription_exists":
        raise HTTPException(
            status_code=409,
            detail="Prescription already exists for this order",
        )

    return result