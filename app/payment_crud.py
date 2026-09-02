from sqlalchemy.orm import Session

from app.models import Order, Payment, User
from app.payment_state import is_valid_payment_transition
from app.payments.providers.base import PaymentIntent, PaymentProvider


def create_payment_for_order(
    db: Session,
    order_id: int,
    amount_kobo: int,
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

    if amount_kobo <= 0:
        return "invalid_amount"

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
        amount_kobo=amount_kobo,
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
    payment = (
        db.query(Payment)
        .filter(Payment.provider_reference == provider_reference)
        .first()
    )

    if payment is None:
        return None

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
