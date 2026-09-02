from app.models import User, Order, Pharmacy, Payment
from app.security import create_access_token


def _patient(db, email="patient@example.com", phone="08000000001"):
    user = User(
        full_name="Payment Patient",
        email=email,
        phone_number=phone,
        hashed_password="hashed",
        role="patient",
    )
    db.add(user)
    db.flush()
    return user


def _admin(db, email="admin-payments@example.com", phone="08000000002"):
    user = User(
        full_name="Payment Admin",
        email=email,
        phone_number=phone,
        hashed_password="hashed",
        role="admin",
    )
    db.add(user)
    db.flush()
    return user


def _order(db, patient, medicine="Paracetamol"):
    pharmacy = Pharmacy(name="Payment Pharmacy", city="Lagos")
    db.add(pharmacy)
    db.flush()

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name=medicine,
        quantity=2,
    )
    db.add(order)
    db.flush()
    return order


def _token(user):
    return create_access_token({"sub": user.email, "role": user.role})


def _create_payment(client, order, patient, amount=150000, idempotency_key=None):
    payload = {"amount_kobo": amount}
    if idempotency_key is not None:
        payload["idempotency_key"] = idempotency_key
    return client.post(
        f"/payments/orders/{order.id}",
        headers={"Authorization": f"Bearer {_token(patient)}"},
        json=payload,
    )


def test_create_payment_requires_authentication(client, db):
    patient = _patient(db)
    order = _order(db, patient)

    response = client.post(
        f"/payments/orders/{order.id}",
        json={"amount_kobo": 150000},
    )

    assert response.status_code == 401


def test_patient_can_create_payment_for_own_order(client, db):
    patient = _patient(db)
    order = _order(db, patient)

    response = _create_payment(client, order, patient)

    assert response.status_code == 201
    data = response.json()
    assert data["order_id"] == order.id
    assert data["patient_id"] == patient.id
    assert data["amount_kobo"] == 150000
    assert data["currency"] == "NGN"
    assert data["status"] == "pending"


def test_patient_cannot_create_payment_for_another_users_order(client, db):
    owner = _patient(db, "owner@example.com", "08000000003")
    other = _patient(db, "other@example.com", "08000000004")
    order = _order(db, owner)

    response = client.post(
        f"/payments/orders/{order.id}",
        headers={"Authorization": f"Bearer {_token(other)}"},
        json={"amount_kobo": 150000},
    )

    assert response.status_code == 404


def test_create_payment_rejects_non_positive_amount(client, db):
    patient = _patient(db)
    order = _order(db, patient)

    for amount in (0, -1):
        response = _create_payment(client, order, patient, amount=amount)
        assert response.status_code == 400


def test_create_payment_rejects_duplicate_payment_for_order(client, db):
    patient = _patient(db)
    order = _order(db, patient)

    first = _create_payment(client, order, patient)
    assert first.status_code == 201

    second = _create_payment(client, order, patient)
    assert second.status_code == 409


def test_idempotency_key_returns_existing_payment(client, db):
    patient = _patient(db)
    order = _order(db, patient)
    payload = {"amount_kobo": 150000, "idempotency_key": "payment-key-1"}

    first = client.post(
        f"/payments/orders/{order.id}",
        headers={"Authorization": f"Bearer {_token(patient)}"},
        json=payload,
    )
    assert first.status_code == 201

    second = client.post(
        f"/payments/orders/{order.id}",
        headers={"Authorization": f"Bearer {_token(patient)}"},
        json=payload,
    )
    assert second.status_code == 201
    assert second.json()["id"] == first.json()["id"]


def test_get_payment_requires_authentication(client, db):
    patient = _patient(db)
    order = _order(db, patient)

    response = client.get(f"/payments/orders/{order.id}")

    assert response.status_code == 401


def test_patient_can_get_own_payment(client, db):
    patient = _patient(db)
    order = _order(db, patient)

    created = _create_payment(client, order, patient)
    assert created.status_code == 201

    response = client.get(
        f"/payments/orders/{order.id}",
        headers={"Authorization": f"Bearer {_token(patient)}"},
    )

    assert response.status_code == 200
    assert response.json()["id"] == created.json()["id"]


def test_patient_cannot_get_another_users_payment(client, db):
    owner = _patient(db, "owner-get@example.com", "08000000005")
    other = _patient(db, "other-get@example.com", "08000000006")
    order = _order(db, owner)

    created = _create_payment(client, order, owner)
    assert created.status_code == 201

    response = client.get(
        f"/payments/orders/{order.id}",
        headers={"Authorization": f"Bearer {_token(other)}"},
    )

    assert response.status_code == 403


def test_admin_can_get_another_users_payment(client, db):
    patient = _patient(db, "admin-view@example.com", "08000000007")
    admin = _admin(db)
    order = _order(db, patient)

    created = _create_payment(client, order, patient)
    assert created.status_code == 201

    response = client.get(
        f"/payments/orders/{order.id}",
        headers={"Authorization": f"Bearer {_token(admin)}"},
    )

    assert response.status_code == 200
    assert response.json()["patient_id"] == patient.id


def test_get_payment_returns_404_when_payment_does_not_exist(client, db):
    patient = _patient(db)
    order = _order(db, patient)

    response = client.get(
        f"/payments/orders/{order.id}",
        headers={"Authorization": f"Bearer {_token(patient)}"},
    )

    assert response.status_code == 404


def test_create_payment_returns_404_for_missing_order(client, db):
    patient = _patient(db)

    response = client.post(
        "/payments/orders/999999",
        headers={"Authorization": f"Bearer {_token(patient)}"},
        json={"amount_kobo": 150000},
    )

    assert response.status_code == 404


def test_transition_payment_requires_admin(client, db):
    patient = _patient(db, "transition-patient@example.com", "08000000008")
    order = _order(db, patient)
    created = _create_payment(client, order, patient)
    assert created.status_code == 201

    response = client.post(
        f"/payments/orders/{order.id}/transition",
        headers={"Authorization": f"Bearer {_token(patient)}"},
        json={"status": "processing"},
    )

    assert response.status_code == 403


def test_admin_can_transition_payment_through_valid_states(client, db):
    patient = _patient(db, "transition-admin-patient@example.com", "08000000009")
    admin = _admin(db, "transition-admin@example.com", "08000000010")
    order = _order(db, patient)
    created = _create_payment(client, order, patient)
    assert created.status_code == 201

    headers = {"Authorization": f"Bearer {_token(admin)}"}

    processing = client.post(
        f"/payments/orders/{order.id}/transition",
        headers=headers,
        json={"status": "processing"},
    )
    assert processing.status_code == 200
    assert processing.json()["status"] == "processing"

    successful = client.post(
        f"/payments/orders/{order.id}/transition",
        headers=headers,
        json={"status": "successful"},
    )
    assert successful.status_code == 200
    assert successful.json()["status"] == "successful"


def test_admin_cannot_make_invalid_payment_transition(client, db):
    patient = _patient(db, "invalid-transition-patient@example.com", "08000000011")
    admin = _admin(db, "invalid-transition-admin@example.com", "08000000012")
    order = _order(db, patient)
    created = _create_payment(client, order, patient)
    assert created.status_code == 201

    response = client.post(
        f"/payments/orders/{order.id}/transition",
        headers={"Authorization": f"Bearer {_token(admin)}"},
        json={"status": "successful"},
    )

    assert response.status_code == 400


def test_patient_can_cancel_pending_payment(client, db):
    patient = _patient(db, "cancel-patient@example.com", "08000000013")
    order = _order(db, patient)
    created = _create_payment(client, order, patient)
    assert created.status_code == 201

    response = client.post(
        f"/payments/orders/{order.id}/cancel",
        headers={"Authorization": f"Bearer {_token(patient)}"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"


def test_patient_cannot_cancel_another_users_payment(client, db):
    owner = _patient(db, "cancel-owner@example.com", "08000000014")
    other = _patient(db, "cancel-other@example.com", "08000000015")
    order = _order(db, owner)
    created = _create_payment(client, order, owner)
    assert created.status_code == 201

    response = client.post(
        f"/payments/orders/{order.id}/cancel",
        headers={"Authorization": f"Bearer {_token(other)}"},
    )

    assert response.status_code == 404


def test_cancel_payment_requires_authentication(client, db):
    patient = _patient(db, "cancel-auth@example.com", "08000000016")
    order = _order(db, patient)
    created = _create_payment(client, order, patient)
    assert created.status_code == 201

    response = client.post(f"/payments/orders/{order.id}/cancel")

    assert response.status_code == 401


def test_patient_cannot_cancel_successful_payment(client, db):
    patient = _patient(db, "cancel-success@example.com", "08000000017")
    admin = _admin(db, "cancel-success-admin@example.com", "08000000018")
    order = _order(db, patient)
    created = _create_payment(client, order, patient)
    assert created.status_code == 201

    admin_headers = {"Authorization": f"Bearer {_token(admin)}"}
    for target in ("processing", "successful"):
        response = client.post(
            f"/payments/orders/{order.id}/transition",
            headers=admin_headers,
            json={"status": target},
        )
        assert response.status_code == 200

    response = client.post(
        f"/payments/orders/{order.id}/cancel",
        headers={"Authorization": f"Bearer {_token(patient)}"},
    )

    assert response.status_code == 400


def test_patient_cannot_initialize_another_users_payment(client, db, monkeypatch):
    owner = _patient(db, "init-owner@example.com", "08000000019")
    other = _patient(db, "init-other@example.com", "08000000020")
    order = _order(db, owner)
    created = _create_payment(client, order, owner)
    assert created.status_code == 201

    response = client.post(
        f"/payments/orders/{order.id}/initialize",
        headers={"Authorization": f"Bearer {_token(other)}"},
    )

    assert response.status_code == 404


def test_admin_cannot_initialize_payment(client, db):
    patient = _patient(db, "init-admin-patient@example.com", "08000000021")
    admin = _admin(db, "init-admin@example.com", "08000000022")
    order = _order(db, patient)
    created = _create_payment(client, order, patient)
    assert created.status_code == 201

    response = client.post(
        f"/payments/orders/{order.id}/initialize",
        headers={"Authorization": f"Bearer {_token(admin)}"},
    )

    assert response.status_code == 403


def test_patient_cannot_confirm_another_users_payment(client, db, monkeypatch):
    owner = _patient(db, "confirm-owner@example.com", "08000000023")
    other = _patient(db, "confirm-other@example.com", "08000000024")
    order = _order(db, owner)
    created = _create_payment(client, order, owner)
    assert created.status_code == 201

    payment = (
        db.query(Payment)
        .filter(Payment.order_id == order.id)
        .first()
    )

    payment.provider_reference = f"AEGIS-PAYMENT-{payment.id}"
    payment.provider = "paystack"
    db.commit()

    response = client.post(
        "/payments/confirm",
        headers={"Authorization": f"Bearer {_token(other)}"},
        json={"provider_reference": payment.provider_reference},
    )

    assert response.status_code == 403


def test_patient_can_confirm_own_payment(client, db, monkeypatch):
    patient = _patient(db, "confirm-own@example.com", "08000000025")
    order = _order(db, patient)
    created = _create_payment(client, order, patient)
    assert created.status_code == 201

    payment = (
        db.query(Payment)
        .filter(Payment.order_id == order.id)
        .first()
    )

    payment.provider_reference = f"AEGIS-PAYMENT-{payment.id}"
    payment.provider = "paystack"
    db.commit()

    class FakeProvider:
        def verify(self, provider_reference):
            from app.payments.providers.base import ProviderResult

            return ProviderResult(
                status="successful",
                provider_reference=provider_reference,
                amount_kobo=payment.amount_kobo,
                raw_status="success",
            )

    monkeypatch.setattr(
        "app.routers.payments.PaystackProvider",
        FakeProvider,
    )

    response = client.post(
        "/payments/confirm",
        headers={"Authorization": f"Bearer {_token(patient)}"},
        json={"provider_reference": payment.provider_reference},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "successful"


def test_admin_can_confirm_another_users_payment(client, db, monkeypatch):
    patient = _patient(db, "confirm-admin-patient@example.com", "08000000026")
    admin = _admin(db, "confirm-admin@example.com", "08000000027")
    order = _order(db, patient)
    created = _create_payment(client, order, patient)
    assert created.status_code == 201

    payment = (
        db.query(Payment)
        .filter(Payment.order_id == order.id)
        .first()
    )

    payment.provider_reference = f"AEGIS-PAYMENT-{payment.id}"
    payment.provider = "paystack"
    db.commit()

    class FakeProvider:
        def verify(self, provider_reference):
            from app.payments.providers.base import ProviderResult

            return ProviderResult(
                status="successful",
                provider_reference=provider_reference,
                amount_kobo=payment.amount_kobo,
                raw_status="success",
            )

    monkeypatch.setattr(
        "app.routers.payments.PaystackProvider",
        FakeProvider,
    )

    response = client.post(
        "/payments/confirm",
        headers={"Authorization": f"Bearer {_token(admin)}"},
        json={"provider_reference": payment.provider_reference},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "successful"


