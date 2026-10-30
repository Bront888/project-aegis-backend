from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.schemas import PrescriptionCreate, PrescriptionResponse, PrescriptionReview
from app import crud
from app.models import User
from app.security import (
    require_patient,
    require_verified_pharmacist,
    require_role,
    require_role_verified,
)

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
        raise HTTPException(status_code=404, detail="Order not found")
    if result == "prescription_exists":
        raise HTTPException(
            status_code=409,
            detail="Prescription already exists for this order",
        )
    return result


@router.get(
    "/orders/{order_id}/prescription",
    response_model=PrescriptionResponse,
)
def get_order_prescription(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_patient),
):
    result = crud.get_prescription_for_order(
        db=db,
        order_id=order_id,
        current_user=current_user,
    )
    if result is None:
        raise HTTPException(status_code=404, detail="Prescription not found")
    return result


@router.get(
    "/prescriptions/order/{order_id}",
    response_model=PrescriptionResponse,
)
def get_prescription_for_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role_verified("patient", "pharmacist", "admin")),
):
    result = crud.get_prescription_for_order(
        db=db,
        order_id=order_id,
        current_user=current_user,
    )
    if result is None:
        raise HTTPException(status_code=404, detail="Prescription not found")
    if result == "forbidden":
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    return result


@router.post(
    "/prescriptions/{prescription_id}/review",
    response_model=PrescriptionResponse,
)
def review_prescription(
    prescription_id: int,
    review: PrescriptionReview,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_pharmacist),
):
    result = crud.review_prescription(
        db=db,
        prescription_id=prescription_id,
        review_data=review,
        current_user=current_user,
    )
    if result is None:
        raise HTTPException(status_code=404, detail="Prescription not found")
    if result == "prescription_already_reviewed":
        raise HTTPException(
            status_code=409,
            detail="Prescription has already been reviewed",
        )
    if result == "invalid_prescription_status":
        raise HTTPException(
            status_code=400,
            detail="Prescription status must be approved or rejected",
        )
    return result


@router.get(
    "/prescriptions/{prescription_id}/audit",
)
def get_prescription_audit(
    prescription_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role_verified("patient", "pharmacist", "admin")),
):
    result = crud.get_prescription_audit(
        db=db,
        prescription_id=prescription_id,
        current_user=current_user,
    )
    if result is None:
        raise HTTPException(status_code=404, detail="Prescription not found")
    if result == "forbidden":
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    return result
