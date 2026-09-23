from app.models import Order, Payment, Pharmacy, User
from app.security import create_access_token


def _admin(db):
    user = User(
        full_name="Finance Admin",
        email="finance-admin@example.com",
        phone_number="08000000950",
        hashed_password="hashed",
        role="admin",
    )
    db.add(user)
    db.flush()
    return user


def _patient(db):
    user = User(
        full_name="Finance Patient",
        email="finance-patient@example.com",
        phone_number="08000000951",
        hashed_password="hashed",
        role="patient",
    )
    db.add(user)
    db.flush()
    return user


def _token(user):
    return create_access_token({"sub": user.email, "role": user.role})


def test_admin_can_list_payment_ledger(client, db):
    admin = _admin(db)
    patient = _patient(db)
    pharmacy = Pharmacy(name="Finance Pharmacy", city="Lagos")
    db.add(pharmacy)
    db.flush()

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Amoxicillin",
        quantity=2,
    )
    db.add(order)
    db.flush()

    payment = Payment(
        order_id=order.id,
        patient_id=patient.id,
        amount_kobo=150000,
        currency="NGN",
        status="successful",
        provider="paystack",
        provider_reference="FINANCE-REF-1",
    )
    db.add(payment)
    db.commit()

    response = client.get(
        "/admin/payments",
        headers={"Authorization": f"Bearer {_token(admin)}"},
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": payment.id,
            "order_id": order.id,
            "patient_id": patient.id,
            "patient_name": "Finance Patient",
            "medicine_name": "Amoxicillin",
            "amount_kobo": 150000,
            "currency": "NGN",
            "status": "successful",
            "provider": "paystack",
            "provider_reference": "FINANCE-REF-1",
            "created_at": payment.created_at.isoformat(),
            "updated_at": payment.updated_at.isoformat(),
        }
    ]


def test_admin_payment_ledger_returns_empty_when_no_payments(client, db):
    admin = _admin(db)

    response = client.get(
        "/admin/payments",
        headers={"Authorization": f"Bearer {_token(admin)}"},
    )

    assert response.status_code == 200
    assert response.json() == []


def test_non_admin_cannot_list_payment_ledger(client, db):
    patient = _patient(db)

    response = client.get(
        "/admin/payments",
        headers={"Authorization": f"Bearer {_token(patient)}"},
    )

    assert response.status_code == 403
