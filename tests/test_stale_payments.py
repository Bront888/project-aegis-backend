from datetime import datetime, timedelta, timezone

from app.models import Order, Payment, Pharmacy, User
from app.payment_crud import STALE_PAYMENT_HOURS, cancel_stale_payments


def _patient(db):
    patient = User(
        full_name="Stale Payment Patient",
        email="stale-payment@example.com",
        phone_number="08000000101",
        hashed_password="hashed",
        role="patient",
    )
    db.add(patient)
    db.flush()
    return patient


def _payment(db, patient, status, created_at):
    pharmacy = Pharmacy(name=f"Stale Pharmacy {created_at.timestamp()}", city="Lagos")
    db.add(pharmacy)
    db.flush()

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=1,
    )
    db.add(order)
    db.flush()

    payment = Payment(
        order_id=order.id,
        patient_id=patient.id,
        amount_kobo=150000,
        currency="NGN",
        status=status,
        created_at=created_at,
        updated_at=created_at,
    )
    db.add(payment)
    db.flush()
    return payment


def test_cancel_stale_payments_cancels_old_pending_and_processing(db):
    patient = _patient(db)
    old = datetime.now(timezone.utc) - timedelta(hours=STALE_PAYMENT_HOURS + 1)

    pending = _payment(db, patient, "pending", old)
    processing = _payment(db, patient, "processing", old - timedelta(minutes=1))

    cancelled_count = cancel_stale_payments(db)

    assert cancelled_count == 2
    assert pending.status == "cancelled"
    assert processing.status == "cancelled"


def test_cancel_stale_payments_leaves_recent_payment_untouched(db):
    patient = _patient(db)
    recent = datetime.now(timezone.utc) - timedelta(hours=STALE_PAYMENT_HOURS - 1)
    payment = _payment(db, patient, "pending", recent)

    cancelled_count = cancel_stale_payments(db)

    assert cancelled_count == 0
    assert payment.status == "pending"


def test_cancel_stale_payments_leaves_terminal_payments_untouched(db):
    patient = _patient(db)
    old = datetime.now(timezone.utc) - timedelta(hours=STALE_PAYMENT_HOURS + 1)

    successful = _payment(db, patient, "successful", old)
    failed = _payment(db, patient, "failed", old - timedelta(minutes=1))
    cancelled = _payment(db, patient, "cancelled", old - timedelta(minutes=2))

    cancelled_count = cancel_stale_payments(db)

    assert cancelled_count == 0
    assert successful.status == "successful"
    assert failed.status == "failed"
    assert cancelled.status == "cancelled"
