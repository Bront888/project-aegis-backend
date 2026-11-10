from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.schemas import (
    PaymentConfirmation,
    PaymentCreate,
    PaymentInitializationResponse,
    PaymentReconciliationResponse,
    PaymentResponse,
    OrderTransition,
)
from app import payment_crud
from app.security import get_verified_active_user, require_admin, require_patient
from app.models import Payment, User
from app.payments.providers.base import PaymentProviderError
from app.payments.providers.paystack import PaystackProvider
from app.payments.reconciliation import reconcile_payment
from app.money import naira_to_kobo


router = APIRouter()

_PAYMENT_GATE_ERRORS = {
    "prescription_review_required": (409, "Prescription review required"),
    "order_not_payable": (409, "This order can no longer be paid"),
    "unpriced_order": (409, "This order has no price and cannot be paid"),
    "amount_mismatch": (400, "Payment amount does not match the order total"),
    "pharmacy_not_ready": (409, "This pharmacy cannot take payments yet"),
}


@router.post(
    "/payments/orders/{order_id}",
    response_model=PaymentResponse,
    status_code=201,
)
def create_payment(
    order_id: int,
    payment: PaymentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_verified_active_user),
):
    amount_kobo = None
    if payment.amount is not None:
        try:
            amount_kobo = naira_to_kobo(payment.amount)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    result = payment_crud.create_payment_for_order(
        db=db,
        order_id=order_id,
        amount_kobo=amount_kobo,
        current_user=current_user,
        idempotency_key=payment.idempotency_key,
    )

    if result is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if result in _PAYMENT_GATE_ERRORS:
        status_code, detail = _PAYMENT_GATE_ERRORS[result]
        raise HTTPException(status_code=status_code, detail=detail)
    if result == "invalid_amount":
        raise HTTPException(status_code=400, detail="Payment amount must be greater than zero")
    if result == "payment_exists":
        raise HTTPException(status_code=409, detail="Payment already exists for this order")
    if result == "idempotency_key_conflict":
        raise HTTPException(status_code=409, detail="Idempotency key already belongs to another payment")

    return result


@router.post(
    "/payments/orders/{order_id}/initialize",
    response_model=PaymentInitializationResponse,
)
def initialize_payment(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_patient),
):
    try:
        result = payment_crud.initialize_payment(
            db=db,
            order_id=order_id,
            current_user=current_user,
            provider=PaystackProvider(),
        )
    except PaymentProviderError as exc:
        raise HTTPException(
            status_code=502,
            detail="Payment provider is currently unavailable",
        ) from exc

    if result is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if result == "payment_not_found":
        raise HTTPException(status_code=404, detail="Payment not found")
    if result in _PAYMENT_GATE_ERRORS:
        status_code, detail = _PAYMENT_GATE_ERRORS[result]
        raise HTTPException(status_code=status_code, detail=detail)

    payment, provider_result = result if isinstance(result, tuple) else (result, None)

    if provider_result is None:
        raise HTTPException(status_code=409, detail="Payment is already initialized")

    if provider_result.authorization_url is None or provider_result.access_code is None:
        raise HTTPException(status_code=502, detail="Payment provider returned incomplete checkout data")

    return {
        "id": payment.id,
        "order_id": payment.order_id,
        "patient_id": payment.patient_id,
        "amount_kobo": payment.amount_kobo,
        "currency": payment.currency,
        "status": payment.status,
        "provider": payment.provider,
        "provider_reference": payment.provider_reference,
        "created_at": payment.created_at,
        "updated_at": payment.updated_at,
        "authorization_url": provider_result.authorization_url,
        "access_code": provider_result.access_code,
    }


@router.post(
    "/payments/confirm",
    response_model=PaymentResponse,
)
def confirm_payment(
    confirmation: PaymentConfirmation,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_verified_active_user),
):
    try:
        result = payment_crud.confirm_payment(
            db=db,
            provider_reference=confirmation.provider_reference,
            current_user=current_user,
            provider=PaystackProvider(),
        )
    except PaymentProviderError as exc:
        raise HTTPException(
            status_code=502,
            detail="Payment provider is currently unavailable",
        ) from exc

    if result is None:
        raise HTTPException(status_code=404, detail="Payment not found")
    if result == "forbidden":
        raise HTTPException(status_code=403, detail="Not authorized to confirm this payment")
    if result == "reference_mismatch":
        raise HTTPException(status_code=502, detail="Payment provider reference mismatch")
    if result == "amount_mismatch":
        raise HTTPException(status_code=400, detail="Payment amount does not match order payment")
    if result == "invalid_transition":
        raise HTTPException(status_code=400, detail="Invalid payment status transition")

    return result


@router.get(
    "/payments/orders/{order_id}",
    response_model=PaymentResponse,
)
def get_payment(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_verified_active_user),
):
    result = payment_crud.get_payment_for_order(
        db=db,
        order_id=order_id,
        current_user=current_user,
    )

    if result is None:
        raise HTTPException(status_code=404, detail="Order or payment not found")
    if result == "forbidden":
        raise HTTPException(status_code=403, detail="Not authorized to view this payment")

    return result


@router.get(
    "/payments/orders/{order_id}/reconcile",
    response_model=PaymentReconciliationResponse,
)
def reconcile_payment_endpoint(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    payment = (
        db.query(Payment)
        .filter(Payment.order_id == order_id)
        .first()
    )

    if payment is None:
        raise HTTPException(status_code=404, detail="Payment not found")

    if payment.provider_reference is None:
        raise HTTPException(status_code=409, detail="Payment is not initialized with a provider reference")

    result = reconcile_payment(
        db=db,
        provider_reference=payment.provider_reference,
        provider=PaystackProvider(),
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
        raise HTTPException(status_code=404, detail="Order not found")
    if result == "forbidden":
        raise HTTPException(status_code=403, detail="Not authorized to transition this payment")
    if result == "payment_not_found":
        raise HTTPException(status_code=404, detail="Payment not found")
    if result == "invalid_transition":
        raise HTTPException(status_code=400, detail="Invalid payment status transition")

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
        raise HTTPException(status_code=404, detail="Order not found")
    if result == "payment_not_found":
        raise HTTPException(status_code=404, detail="Payment not found")
    if result == "invalid_transition":
        raise HTTPException(status_code=400, detail="Payment cannot be cancelled from its current status")

    return result


@router.post("/payments/maintenance/cancel-stale", status_code=200)
def cancel_stale_payments(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    cancelled_count = payment_crud.cancel_stale_payments(db)
    return {"status": "processed", "cancelled_count": cancelled_count}
