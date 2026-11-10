from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app import config
from app.models import Order, Payment, Prescription, User
from app.order_view import payment_allowed
from app.payment_state import is_valid_payment_transition
from app.payments.confirmation import confirm_payment_by_reference
from app.payments.providers.base import PaymentIntent, PaymentProvider


STALE_PAYMENT_HOURS = 24


def _payment_gate(db: Session, order: Order) -> str | None:
    """Rules that must hold before money may be requested for an order."""
    if order.total_kobo is None:
        if not config.ALLOW_LEGACY_UNPRICED_PAYMENTS:
            return "unpriced_order"
        return None
    if order.status != "pending":
        return "order_not_payable"
    prescription = (
        db.query(Prescription).filter(Prescription.order_id == order.id).first()
    )
    if not payment_allowed(order, prescription):
        return "prescription_review_required"
    return None


def _split_for(db: Session, order: Order, payment):
    """(subaccount_code, main_account_share_kobo) for a priced order whose
    pharmacy has an active payout account; None for no split."""
    if order.total_kobo is None or order.pharmacy_payout_kobo is None:
        return None
    from app.payouts.service import current

    account = current(db, "pharmacy", order.pharmacy_id, "active")
    if account is None or not account.paystack_subaccount_code:
        return "pharmacy_not_ready" if config.REQUIRE_PAYOUT_ACCOUNT else None
    main_share = payment.amount_kobo - order.pharmacy_payout_kobo
    if main_share < 0:
        return "pharmacy_not_ready"
    return account.paystack_subaccount_code, main_share


def create_payment_for_order(
    db: Session,
    order_id: int,
    amount_kobo: int | None,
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

    gate = _payment_gate(db, order)
    if gate is not None:
        return gate

    if order.total_kobo is not None:
        # The server price is the only price. A client amount may be sent
        # for compatibility but must match exactly.
        if amount_kobo is not None and amount_kobo != order.total_kobo:
            return "amount_mismatch"
        amount_kobo = order.total_kobo
    elif amount_kobo is None:
        return "invalid_amount"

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

    if payment.provider_reference is None:
        gate = _payment_gate(db, order)
        if gate is not None:
            return gate

    if payment.provider_reference is not None:
        return payment

    split = _split_for(db, order, payment)
    if split == "pharmacy_not_ready":
        return split

    reference = f"AEGIS-PAYMENT-{payment.id}"
    result = provider.initialize(
        PaymentIntent(
            amount_kobo=payment.amount_kobo,
            currency=payment.currency,
            customer_email=current_user.email,
            reference=reference,
            subaccount_code=split[0] if split else None,
            transaction_charge_kobo=split[1] if split else None,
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
