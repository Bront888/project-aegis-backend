from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.models import Order, Payment, User
from app.schemas import AdminPaymentLedgerItem
from app.security import require_admin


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
