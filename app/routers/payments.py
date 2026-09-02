from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.schemas import PaymentCreate, PaymentResponse, OrderTransition
from app import payment_crud
from app.security import get_current_active_user, require_admin, require_patient
from app.models import User


router = APIRouter()


@router.post(
    "/payments/orders/{order_id}",
    response_model=PaymentResponse,
    status_code=201,
)
def create_payment(
    order_id: int,
    payment: PaymentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    result = payment_crud.create_payment_for_order(
        db=db,
        order_id=order_id,
        amount_kobo=payment.amount_kobo,
        current_user=current_user,
        idempotency_key=payment.idempotency_key,
    )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found",
        )

    if result == "invalid_amount":
        raise HTTPException(
            status_code=400,
            detail="Payment amount must be greater than zero",
        )

    if result == "payment_exists":
        raise HTTPException(
            status_code=409,
            detail="Payment already exists for this order",
        )

    if result == "idempotency_key_conflict":
        raise HTTPException(
            status_code=409,
            detail="Idempotency key already belongs to another payment",
        )

    return result


@router.get(
    "/payments/orders/{order_id}",
    response_model=PaymentResponse,
)
def get_payment(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    result = payment_crud.get_payment_for_order(
        db=db,
        order_id=order_id,
        current_user=current_user,
    )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Order or payment not found",
        )

    if result == "forbidden":
        raise HTTPException(
            status_code=403,
            detail="Not authorized to view this payment",
        )

    return result


@router.post(
    "/payments/orders/{order_id}/transition",
    response_model=PaymentResponse,
)
def transition_payment(
    order_id: int,
    transition: OrderTransition,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    result = payment_crud.transition_payment(
        db=db,
        order_id=order_id,
        target_status=transition.status,
        current_user=current_user,
    )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found",
        )

    if result == "forbidden":
        raise HTTPException(
            status_code=403,
            detail="Not authorized to transition this payment",
        )

    if result == "payment_not_found":
        raise HTTPException(
            status_code=404,
            detail="Payment not found",
        )

    if result == "invalid_transition":
        raise HTTPException(
            status_code=400,
            detail="Invalid payment status transition",
        )

    return result


@router.post(
    "/payments/orders/{order_id}/cancel",
    response_model=PaymentResponse,
)
def cancel_payment(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_patient),
):
    result = payment_crud.cancel_payment_for_patient(
        db=db,
        order_id=order_id,
        current_user=current_user,
    )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found",
        )

    if result == "payment_not_found":
        raise HTTPException(
            status_code=404,
            detail="Payment not found",
        )

    if result == "invalid_transition":
        raise HTTPException(
            status_code=400,
            detail="Payment cannot be cancelled from its current status",
        )

    return result
