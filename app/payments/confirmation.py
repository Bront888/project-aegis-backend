from sqlalchemy.orm import Session

from app.models import Payment, User
from app.payment_state import is_valid_payment_transition
from app.payments.providers.base import PaymentProvider


def confirm_payment_by_reference(
    db: Session,
    provider_reference: str,
    provider: PaymentProvider,
    current_user: User | None = None,
):
    payment = (
        db.query(Payment)
        .filter(Payment.provider_reference == provider_reference)
        .first()
    )

    if payment is None:
        return None

    if current_user is not None:
        if payment.patient_id != current_user.id and current_user.role != "admin":
            return "forbidden"

    if payment.status in {"successful", "failed", "cancelled"}:
        return payment

    result = provider.verify(provider_reference)

    if result.provider_reference != provider_reference:
        return "reference_mismatch"

    if result.amount_kobo != payment.amount_kobo:
        return "amount_mismatch"

    if result.status == payment.status:
        return payment

    if result.status == "successful":
        if payment.status == "pending":
            if not is_valid_payment_transition(payment.status, "processing"):
                return "invalid_transition"
            payment.status = "processing"

        if not is_valid_payment_transition(payment.status, "successful"):
            return "invalid_transition"

        payment.status = "successful"
    elif result.status in {"processing", "failed"}:
        if not is_valid_payment_transition(payment.status, result.status):
            return "invalid_transition"
        payment.status = result.status
    else:
        return "invalid_transition"

    db.commit()
    db.refresh(payment)

    return payment
