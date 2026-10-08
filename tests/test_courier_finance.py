from datetime import date

from app.crud import complete_delivery
from app.models import (
    CourierEarning,
    CourierEarningPolicy,
    CourierLedgerEntry,
    CourierProfile,
    Order,
    Pharmacy,
    User,
)
from app.security import create_access_token


def _courier(db, email, phone):
    user = User(
        full_name="Test Courier",
        email=email,
        phone_number=phone,
        hashed_password="hashed",
        role="courier",
    )
    db.add(user)
    db.flush()
    db.add(
        CourierProfile(
            user_id=user.id,
            government_id_type="NIN",
            government_id_number=f"NIN-{user.id}",
            government_id_document="nin.pdf",
            profile_document="profile.pdf",
            vehicle_type="Motorcycle",
            vehicle_registration_number=f"REG-{user.id}",
            driver_license_number=f"DL-{user.id}",
            driver_license_expiry_date=date(2029, 1, 1),
            driver_license_document="license.pdf",
            delivery_coverage_area="Lagos",
            emergency_contact_name="Emergency",
            emergency_contact_relationship="Sibling",
            emergency_contact_phone="08000000000",
            verification_status="verified",
        )
    )
    db.commit()
    db.refresh(user)
    return user


def _order(db, courier, medicine="Paracetamol"):
    pharmacy = Pharmacy(name="Test Pharmacy", city="Lagos")
    patient = User(
        full_name="Patient",
        email=f"patient-{courier.id}@example.com",
        phone_number=f"08000000{courier.id:03d}",
        hashed_password="hashed",
        role="patient",
    )
    db.add_all([pharmacy, patient])
    db.flush()
    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=courier.id,
        medicine_name=medicine,
        quantity=1,
        status="out_for_delivery",
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    return order


def test_completed_delivery_creates_one_courier_earning_and_ledger_entry(db):
    courier = _courier(db, "finance-courier@example.com", "08000000101")
    order = _order(db, courier)

    result = complete_delivery(db, order.id, courier)

    assert result.status == "delivered"

    earning = db.query(CourierEarning).filter(CourierEarning.order_id == order.id).one()
    ledger = db.query(CourierLedgerEntry).filter(
        CourierLedgerEntry.earning_id == earning.id
    ).one()

    assert earning.courier_id == courier.id
    assert earning.amount_kobo == 50_000
    assert earning.currency == "NGN"
    assert earning.status == "available"
    assert ledger.amount_kobo == 50_000
    assert ledger.entry_type == "earning"


def test_repeated_delivery_completion_does_not_create_duplicate_earning(db):
    courier = _courier(db, "duplicate-finance@example.com", "08000000102")
    order = _order(db, courier)

    first = complete_delivery(db, order.id, courier)
    second = complete_delivery(db, order.id, courier)

    assert first.status == "delivered"
    assert second == "order_not_out_for_delivery"
    assert db.query(CourierEarning).filter(CourierEarning.order_id == order.id).count() == 1
    assert db.query(CourierLedgerEntry).filter(
        CourierLedgerEntry.earning_id.is_not(None)
    ).count() == 1


def test_courier_earnings_summary_is_scoped_to_current_courier(client, db):
    courier_one = _courier(db, "summary-one@example.com", "08000000103")
    courier_two = _courier(db, "summary-two@example.com", "08000000104")

    order_one = _order(db, courier_one, "Amoxicillin")
    order_two = _order(db, courier_two, "Ibuprofen")
    complete_delivery(db, order_one.id, courier_one)
    complete_delivery(db, order_two.id, courier_two)

    token = create_access_token({"sub": courier_one.email, "role": courier_one.role})
    response = client.get(
        "/courier/earnings",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["available_balance_kobo"] == 50_000
    assert data["total_earned_kobo"] == 50_000
    assert data["pending_earnings_kobo"] == 0
    assert len(data["recent_earnings"]) == 1
    assert data["recent_earnings"][0]["order_id"] == order_one.id


def test_pending_courier_cannot_read_earnings(client, db):
    courier = _courier(db, "pending-finance@example.com", "08000000105")
    profile = db.query(CourierProfile).filter(
        CourierProfile.user_id == courier.id
    ).one()
    profile.verification_status = "pending"
    db.commit()

    token = create_access_token({"sub": courier.email, "role": courier.role})
    response = client.get(
        "/courier/earnings",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403


def test_active_earning_policy_controls_delivery_earning(db):
    courier = _courier(db, "policy-finance@example.com", "08000000106")
    policy = CourierEarningPolicy(
        amount_kobo=75_000,
        currency="NGN",
        active=True,
    )
    db.add(policy)
    db.commit()

    order = _order(db, courier)
    complete_delivery(db, order.id, courier)

    earning = db.query(CourierEarning).filter(
        CourierEarning.order_id == order.id
    ).one()
    assert earning.amount_kobo == 75_000


def test_courier_can_read_earnings_history(client, db):
    courier = _courier(db, "history-finance@example.com", "08000000107")
    order = _order(db, courier, "Paracetamol")
    complete_delivery(db, order.id, courier)

    token = create_access_token({"sub": courier.email, "role": courier.role})
    response = client.get(
        "/courier/earnings/history",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["order_id"] == order.id
    assert data[0]["amount_kobo"] == 50_000
