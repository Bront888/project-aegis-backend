from app.models import Order, Payment, Pharmacy, User
from app.security import create_access_token


def _token(user):
    return create_access_token({"sub": user.email, "role": user.role})


def _admin(db):
    admin = User(
        full_name="Payment Detail Admin",
        email="admin.order.payment@example.com",
        phone_number="08000000901",
        hashed_password="hashed",
        role="admin",
    )
    db.add(admin)
    db.flush()
    return admin


def _patient(db):
    patient = User(
        full_name="Payment Detail Patient",
        email="payment.detail.patient@example.com",
        phone_number="08000000902",
        hashed_password="hashed",
        role="patient",
    )
    db.add(patient)
    db.flush()
    return patient


def _order(db, patient):
    pharmacy = Pharmacy(name="Payment Detail Pharmacy", city="Lagos")
    db.add(pharmacy)
    db.flush()

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Amoxicillin",
        quantity=2,
        status="processing",
        prescription_required=True,
    )
    db.add(order)
    db.flush()
    return order


def test_admin_order_detail_includes_payment_context(client, db):
    admin = _admin(db)
    patient = _patient(db)
    order = _order(db, patient)

    payment = Payment(
        order_id=order.id,
        patient_id=patient.id,
        amount_kobo=150000,
        currency="NGN",
        status="successful",
        provider="paystack",
        provider_reference="AEGIS-PAYMENT-DETAIL-1",
    )
    db.add(payment)
    db.commit()
    db.refresh(payment)

    response = client.get(
        f"/admin/orders/{order.id}",
        headers={"Authorization": f"Bearer {_token(admin)}"},
    )

    assert response.status_code == 200
    assert response.json()["payment_id"] == payment.id
    assert response.json()["payment_amount_kobo"] == 150000
    assert response.json()["payment_currency"] == "NGN"
    assert response.json()["payment_status"] == "successful"
    assert response.json()["payment_provider"] == "paystack"
    assert response.json()["payment_provider_reference"] == "AEGIS-PAYMENT-DETAIL-1"


def test_admin_order_detail_allows_missing_payment(client, db):
    admin = _admin(db)
    patient = _patient(db)
    order = _order(db, patient)
    db.commit()

    response = client.get(
        f"/admin/orders/{order.id}",
        headers={"Authorization": f"Bearer {_token(admin)}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["payment_id"] is None
    assert data["payment_amount_kobo"] is None
    assert data["payment_currency"] is None
    assert data["payment_status"] is None
    assert data["payment_provider"] is None
    assert data["payment_provider_reference"] is None
