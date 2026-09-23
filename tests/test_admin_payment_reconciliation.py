from app.models import Order, Payment, Pharmacy, User
from app.payments.providers.base import ProviderResult, PaymentProviderError
from app.security import create_access_token


def _admin(db):
    user = User(
        full_name="Reconciliation Admin",
        email="reconciliation-admin@example.com",
        phone_number="08000000960",
        hashed_password="hashed",
        role="admin",
    )
    db.add(user)
    db.flush()
    return user


def _patient(db):
    user = User(
        full_name="Reconciliation Patient",
        email="reconciliation-patient@example.com",
        phone_number="08000000961",
        hashed_password="hashed",
        role="patient",
    )
    db.add(user)
    db.flush()
    return user


def _token(user):
    return create_access_token({"sub": user.email, "role": user.role})


def _payment(db, patient=None):
    patient = patient or _patient(db)
    pharmacy = Pharmacy(name="Reconciliation Pharmacy", city="Lagos")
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
        provider_reference=f"RECON-{order.id}",
    )
    db.add(payment)
    db.commit()
    return payment


def test_admin_can_reconcile_payment(client, db, monkeypatch):
    admin = _admin(db)
    payment = _payment(db)

    class FakeProvider:
        def verify(self, provider_reference):
            return ProviderResult(
                status="successful",
                provider_reference=provider_reference,
                amount_kobo=payment.amount_kobo,
                raw_status="success",
            )

    monkeypatch.setattr(
        "app.routers.admin_payments.PaystackProvider",
        FakeProvider,
    )

    response = client.get(
        f"/admin/payments/{payment.id}/reconcile",
        headers={"Authorization": f"Bearer {_token(admin)}"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "payment_id": payment.id,
        "provider_reference": payment.provider_reference,
        "local_status": "successful",
        "provider_status": "successful",
        "local_amount_kobo": 150000,
        "provider_amount_kobo": 150000,
        "reference_match": True,
        "amount_match": True,
        "status_match": True,
        "has_discrepancy": False,
    }


def test_non_admin_cannot_reconcile_payment(client, db):
    patient = _patient(db)
    payment = _payment(db, patient=patient)

    response = client.get(
        f"/admin/payments/{payment.id}/reconcile",
        headers={"Authorization": f"Bearer {_token(patient)}"},
    )

    assert response.status_code == 403


def test_admin_reconciliation_returns_404_for_unknown_payment(client, db):
    admin = _admin(db)

    response = client.get(
        "/admin/payments/999999/reconcile",
        headers={"Authorization": f"Bearer {_token(admin)}"},
    )

    assert response.status_code == 404


def test_admin_reconciliation_returns_409_without_provider_reference(client, db):
    admin = _admin(db)
    payment = _payment(db)
    payment.provider_reference = None
    db.commit()

    response = client.get(
        f"/admin/payments/{payment.id}/reconcile",
        headers={"Authorization": f"Bearer {_token(admin)}"},
    )

    assert response.status_code == 409


def test_admin_reconciliation_reports_amount_discrepancy(client, db, monkeypatch):
    admin = _admin(db)
    payment = _payment(db)

    class FakeProvider:
        def verify(self, provider_reference):
            return ProviderResult(
                status="successful",
                provider_reference=provider_reference,
                amount_kobo=149000,
                raw_status="success",
            )

    monkeypatch.setattr(
        "app.routers.admin_payments.PaystackProvider",
        FakeProvider,
    )

    response = client.get(
        f"/admin/payments/{payment.id}/reconcile",
        headers={"Authorization": f"Bearer {_token(admin)}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["reference_match"] is True
    assert data["amount_match"] is False
    assert data["status_match"] is True
    assert data["has_discrepancy"] is True


def test_admin_reconciliation_reports_status_discrepancy(client, db, monkeypatch):
    admin = _admin(db)
    payment = _payment(db)

    class FakeProvider:
        def verify(self, provider_reference):
            return ProviderResult(
                status="failed",
                provider_reference=provider_reference,
                amount_kobo=payment.amount_kobo,
                raw_status="failed",
            )

    monkeypatch.setattr(
        "app.routers.admin_payments.PaystackProvider",
        FakeProvider,
    )

    response = client.get(
        f"/admin/payments/{payment.id}/reconcile",
        headers={"Authorization": f"Bearer {_token(admin)}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["reference_match"] is True
    assert data["amount_match"] is True
    assert data["status_match"] is False
    assert data["has_discrepancy"] is True


def test_admin_reconciliation_reports_reference_discrepancy(client, db, monkeypatch):
    admin = _admin(db)
    payment = _payment(db)

    class FakeProvider:
        def verify(self, provider_reference):
            return ProviderResult(
                status="successful",
                provider_reference="DIFFERENT-REFERENCE",
                amount_kobo=payment.amount_kobo,
                raw_status="success",
            )

    monkeypatch.setattr(
        "app.routers.admin_payments.PaystackProvider",
        FakeProvider,
    )

    response = client.get(
        f"/admin/payments/{payment.id}/reconcile",
        headers={"Authorization": f"Bearer {_token(admin)}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["reference_match"] is False
    assert data["amount_match"] is True
    assert data["status_match"] is True
    assert data["has_discrepancy"] is True


def test_admin_reconciliation_handles_provider_failure(client, db, monkeypatch):
    admin = _admin(db)
    payment = _payment(db)

    class FakeProvider:
        def verify(self, provider_reference):
            raise PaymentProviderError("provider unavailable")

    monkeypatch.setattr(
        "app.routers.admin_payments.PaystackProvider",
        FakeProvider,
    )

    response = client.get(
        f"/admin/payments/{payment.id}/reconcile",
        headers={"Authorization": f"Bearer {_token(admin)}"},
    )

    assert response.status_code == 502
    assert response.json()["detail"] == "Payment provider is currently unavailable"
