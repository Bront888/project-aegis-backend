from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import Order, Payment, User
from app.payment_state import is_valid_payment_transition
from app.payments.confirmation import confirm_payment_by_reference
from app.payments.providers.base import PaymentIntent, PaymentProvider


STALE_PAYMENT_HOURS = 24


def create_payment_for_order(
    db: Session,
    order_id: int,
    current_user: User,
    idempotency_key: str | None = None,
):
    order = (
        db.query(Order)
        .filter(
            Order.id == order_id,
            Order.patient_id == current_user.id,
        )
        .first()
    )

    if order is None:
        return None

    if order.total_amount_kobo is None or order.total_amount_kobo <= 0:
        return "order_amount_unavailable"

    if idempotency_key is not None:
        existing_key = (
            db.query(Payment)
            .filter(Payment.idempotency_key == idempotency_key)
            .first()
        )

        if existing_key is not None:
            if existing_key.order_id == order.id and existing_key.patient_id == current_user.id:
                return existing_key
            return "idempotency_key_conflict"

    existing_payment = (
        db.query(Payment)
        .filter(Payment.order_id == order.id)
        .first()
    )

    if existing_payment is not None:
        return "payment_exists"

    payment = Payment(
        order_id=order.id,
        patient_id=current_user.id,
        amount_kobo=order.total_amount_kobo,
        currency="NGN",
        status="pending",
        idempotency_key=idempotency_key,
    )

    db.add(payment)
    db.commit()
    db.refresh(payment)

    return payment


def initialize_payment(
    db: Session,
    order_id: int,
    current_user: User,
    provider: PaymentProvider,
):
    order = (
        db.query(Order)
        .filter(
            Order.id == order_id,
            Order.patient_id == current_user.id,
        )
        .first()
    )

    if order is None:
        return None

    payment = (
        db.query(Payment)
        .filter(Payment.order_id == order.id)
        .first()
    )

    if payment is None:
        return "payment_not_found"

    if payment.provider_reference is not None:
        return payment

    if order.total_amount_kobo is None or payment.amount_kobo != order.total_amount_kobo:
        return "payment_amount_mismatch"

    reference = f"AEGIS-PAYMENT-{payment.id}"
    result = provider.initialize(
        PaymentIntent(
            amount_kobo=payment.amount_kobo,
            currency=payment.currency,
            customer_email=current_user.email,
            reference=reference,
        )
    )

    payment.provider = "paystack"
    payment.provider_reference = result.provider_reference
    db.commit()
    db.refresh(payment)

    return payment, result


def confirm_payment(
    db: Session,
    provider_reference: str,
    current_user: User,
    provider: PaymentProvider,
):
    return confirm_payment_by_reference(
        db=db,
        provider_reference=provider_reference,
        provider=provider,
        current_user=current_user,
    )


def get_payment_for_order(
    db: Session,
    order_id: int,
    current_user: User,
):
    order = (
        db.query(Order)
        .filter(Order.id == order_id)
        .first()
    )

    if order is None:
        return None

    if current_user.role != "admin" and order.patient_id != current_user.id:
        return "forbidden"

    return (
        db.query(Payment)
        .filter(Payment.order_id == order.id)
        .first()
    )


def transition_payment(
    db: Session,
    order_id: int,
    target_status: str,
    current_user: User,
):
    if current_user.role != "admin":
        return "forbidden"

    order = (
        db.query(Order)
        .filter(Order.id == order_id)
        .first()
    )

    if order is None:
        return None

    payment = (
        db.query(Payment)
        .filter(Payment.order_id == order.id)
        .first()
    )

    if payment is None:
        return "payment_not_found"

    if not is_valid_payment_transition(
        payment.status,
        target_status,
    ):
        return "invalid_transition"

    payment.status = target_status

    db.commit()
    db.refresh(payment)

    return payment


def cancel_payment_for_patient(
    db: Session,
    order_id: int,
    current_user: User,
):
    order = (
        db.query(Order)
        .filter(
            Order.id == order_id,
            Order.patient_id == current_user.id,
        )
        .first()
    )

    if order is None:
        return None

    payment = (
        db.query(Payment)
        .filter(Payment.order_id == order.id)
        .first()
    )

    if payment is None:
        return "payment_not_found"

    if not is_valid_payment_transition(payment.status, "cancelled"):
        return "invalid_transition"

    payment.status = "cancelled"

    db.commit()
    db.refresh(payment)

    return payment


def cancel_stale_payments(db: Session):
    """Cancel non-terminal payments older than the stale-payment window."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=STALE_PAYMENT_HOURS)

    stale_payments = (
        db.query(Payment)
        .filter(
            Payment.status.in_(["pending", "processing"]),
            Payment.created_at < cutoff,
        )
        .all()
    )

    cancelled_count = 0

    for payment in stale_payments:
        if is_valid_payment_transition(payment.status, "cancelled"):
            payment.status = "cancelled"
            cancelled_count += 1

    if cancelled_count:
        db.commit()

    return cancelled_count
