from sqlalchemy.orm import Session

from app.models import Payment, User
from app.payment_state import is_valid_payment_transition
from app.payments.providers.base import PaymentProvider


TERMINAL_PAYMENT_STATUSES = {"successful", "failed", "cancelled"}


def _get_payment_for_update(db: Session, provider_reference: str):
    return (
        db.query(Payment)
        .filter(Payment.provider_reference == provider_reference)
        .with_for_update()
        .first()
    )


def confirm_payment_by_reference(
    db: Session,
    provider_reference: str,
    provider: PaymentProvider,
    current_user: User | None = None,
):
    payment = _get_payment_for_update(db, provider_reference)

    if payment is None:
        return None

    if current_user is not None:
        if payment.patient_id != current_user.id and current_user.role != "admin":
            return "forbidden"

    if payment.status in TERMINAL_PAYMENT_STATUSES:
        return payment

    result = provider.verify(provider_reference)

    if result.provider_reference != provider_reference:
        return "reference_mismatch"

    if result.amount_kobo != payment.amount_kobo:
        return "amount_mismatch"

    if result.status == payment.status:
        return payment

    target_status = result.status

    if result.status == "successful":
        if payment.status == "pending":
            if not is_valid_payment_transition(payment.status, "processing"):
                return "invalid_transition"
            target_status = "successful"
        elif not is_valid_payment_transition(payment.status, "successful"):
            return "invalid_transition"
    elif result.status in {"processing", "failed"}:
        if not is_valid_payment_transition(payment.status, result.status):
            return "invalid_transition"
    else:
        return "invalid_transition"

    updated = (
        db.query(Payment)
        .filter(
            Payment.id == payment.id,
            Payment.status == payment.status,
        )
        .update(
            {Payment.status: target_status},
            synchronize_session=False,
        )
    )

    if updated == 0:
        db.rollback()
        latest_payment = (
            db.query(Payment)
            .filter(Payment.id == payment.id)
            .first()
        )

        if latest_payment is not None and latest_payment.status in TERMINAL_PAYMENT_STATUSES:
            if current_user is not None:
                if (
                    latest_payment.patient_id != current_user.id
                    and current_user.role != "admin"
                ):
                    return "forbidden"
            return latest_payment

        return "invalid_transition"

    db.commit()
    db.refresh(payment)

    return payment
