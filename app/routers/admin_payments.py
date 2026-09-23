from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.models import Order, Payment, User
from app.schemas import AdminPaymentLedgerItem, AdminPaymentReconciliationResponse
from app.security import require_admin
from app.payments.providers.base import PaymentProviderError
from app.payments.providers.paystack import PaystackProvider
from app.payments.reconciliation import reconcile_payment


router = APIRouter(prefix="/admin/payments", tags=["admin-payments"])


@router.get("", response_model=list[AdminPaymentLedgerItem])
def list_admin_payments(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    payments = db.query(Payment).order_by(Payment.id.desc()).all()

    results = []
    for payment in payments:
        order = db.query(Order).filter(Order.id == payment.order_id).first()
        patient = db.query(User).filter(User.id == payment.patient_id).first()

        if order is None or patient is None:
            continue

        results.append(
            AdminPaymentLedgerItem(
                id=payment.id,
                order_id=order.id,
                patient_id=patient.id,
                patient_name=patient.full_name,
                medicine_name=order.medicine_name,
                amount_kobo=payment.amount_kobo,
                currency=payment.currency,
                status=payment.status,
                provider=payment.provider,
                provider_reference=payment.provider_reference,
                created_at=payment.created_at,
                updated_at=payment.updated_at,
            )
        )

    return results


@router.get(
    "/{payment_id}/reconcile",
    response_model=AdminPaymentReconciliationResponse,
)
def reconcile_admin_payment(
    payment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    payment = db.query(Payment).filter(Payment.id == payment_id).first()

    if payment is None:
        raise HTTPException(status_code=404, detail="Payment not found")

    if payment.provider_reference is None:
        raise HTTPException(
            status_code=409,
            detail="Payment is not initialized with a provider reference",
        )

    try:
        result = reconcile_payment(
            db=db,
            provider_reference=payment.provider_reference,
            provider=PaystackProvider(),
        )
    except PaymentProviderError as exc:
        raise HTTPException(
            status_code=502,
            detail="Payment provider is currently unavailable",
        ) from exc

    if result is None:
        raise HTTPException(status_code=404, detail="Payment not found")

    return result
