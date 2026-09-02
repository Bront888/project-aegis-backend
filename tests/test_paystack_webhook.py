import hashlib
import hmac
import json

from app.models import Order, Payment, Pharmacy, User
from app.payments import webhooks
from app.payments.providers.base import ProviderResult


class FakePaystackProvider:
    calls = 0

    def verify(self, provider_reference: str) -> ProviderResult:
        self.calls += 1
        return ProviderResult(
            status="successful",
            provider_reference=provider_reference,
            amount_kobo=150000,
            raw_status="success",
        )


def _patient(db):
    user = User(
        full_name="Webhook Patient",
        email="webhook@example.com",
        phone_number="08000000111",
        hashed_password="hashed",
        role="patient",
    )
    db.add(user)
    db.flush()
    return user


def _payment(db, patient):
    pharmacy = Pharmacy(name="Webhook Pharmacy", city="Lagos")
    db.add(pharmacy)
    db.flush()

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=2,
    )
    db.add(order)
    db.flush()

    payment = Payment(
        order_id=order.id,
        patient_id=patient.id,
        amount_kobo=150000,
        currency="NGN",
        status="pending",
        provider="paystack",
        provider_reference="AEGIS-PAYMENT-1",
    )
    db.add(payment)
    db.commit()
    db.refresh(payment)
    return payment


def _signed_payload(payload: dict, secret: str):
    body = json.dumps(payload, separators=(",", ":")).encode()
    signature = hmac.new(secret.encode(), body, hashlib.sha512).hexdigest()
    return body, signature


def test_paystack_webhook_rejects_invalid_signature(client, db, monkeypatch):
    monkeypatch.setattr(webhooks, "PAYSTACK_SECRET_KEY", "test-secret")

    response = client.post(
        "/payments/webhooks/paystack",
        content=b'{"event":"charge.success","data":{"reference":"AEGIS-PAYMENT-1"}}',
        headers={"x-paystack-signature": "invalid"},
    )

    assert response.status_code == 401


def test_paystack_webhook_rejects_malformed_json(client, db, monkeypatch):
    monkeypatch.setattr(webhooks, "PAYSTACK_SECRET_KEY", "test-secret")

    body = b'{"event":"charge.success",'
    signature = hmac.new(b"test-secret", body, hashlib.sha512).hexdigest()

    response = client.post(
        "/payments/webhooks/paystack",
        content=body,
        headers={"x-paystack-signature": signature},
    )

    assert response.status_code == 400


def test_paystack_webhook_rejects_non_object_json(client, db, monkeypatch):
    monkeypatch.setattr(webhooks, "PAYSTACK_SECRET_KEY", "test-secret")

    body = b"[]"
    signature = hmac.new(b"test-secret", body, hashlib.sha512).hexdigest()

    response = client.post(
        "/payments/webhooks/paystack",
        content=body,
        headers={"x-paystack-signature": signature},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid webhook payload shape"


def test_paystack_webhook_ignores_missing_event(client, db, monkeypatch):
    monkeypatch.setattr(webhooks, "PAYSTACK_SECRET_KEY", "test-secret")

    body, signature = _signed_payload({}, "test-secret")
    response = client.post(
        "/payments/webhooks/paystack",
        content=body,
        headers={"x-paystack-signature": signature},
    )

    assert response.status_code == 200
    assert response.json() == {"status": "ignored"}


def test_paystack_webhook_rejects_invalid_data_shape(client, db, monkeypatch):
    monkeypatch.setattr(webhooks, "PAYSTACK_SECRET_KEY", "test-secret")

    payload = {"event": "charge.success", "data": []}
    body, signature = _signed_payload(payload, "test-secret")

    response = client.post(
        "/payments/webhooks/paystack",
        content=body,
        headers={"x-paystack-signature": signature},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid webhook payload shape"


def test_paystack_webhook_ignores_missing_reference(client, db, monkeypatch):
    monkeypatch.setattr(webhooks, "PAYSTACK_SECRET_KEY", "test-secret")

    body, signature = _signed_payload(
        {"event": "charge.success", "data": {}},
        "test-secret",
    )

    response = client.post(
        "/payments/webhooks/paystack",
        content=body,
        headers={"x-paystack-signature": signature},
    )

    assert response.status_code == 200
    assert response.json() == {"status": "ignored"}


def test_paystack_webhook_ignores_non_string_reference(client, db, monkeypatch):
    monkeypatch.setattr(webhooks, "PAYSTACK_SECRET_KEY", "test-secret")

    body, signature = _signed_payload(
        {"event": "charge.success", "data": {"reference": 123}},
        "test-secret",
    )

    response = client.post(
        "/payments/webhooks/paystack",
        content=body,
        headers={"x-paystack-signature": signature},
    )

    assert response.status_code == 200
    assert response.json() == {"status": "ignored"}


def test_paystack_webhook_processes_charge_success(client, db, monkeypatch):
    monkeypatch.setattr(webhooks, "PAYSTACK_SECRET_KEY", "test-secret")
    monkeypatch.setattr(webhooks, "PaystackProvider", FakePaystackProvider)

    patient = _patient(db)
    payment = _payment(db, patient)

    payload = {
        "event": "charge.success",
        "data": {
            "reference": payment.provider_reference,
            "amount": payment.amount_kobo,
            "currency": payment.currency,
        },
    }
    body, signature = _signed_payload(payload, "test-secret")

    response = client.post(
        "/payments/webhooks/paystack",
        content=body,
        headers={"x-paystack-signature": signature},
    )

    assert response.status_code == 200
    assert response.json() == {"status": "processed"}

    db.refresh(payment)
    assert payment.status == "successful"


def test_paystack_webhook_is_idempotent_for_repeated_success(client, db, monkeypatch):
    monkeypatch.setattr(webhooks, "PAYSTACK_SECRET_KEY", "test-secret")
    provider = FakePaystackProvider()
    monkeypatch.setattr(webhooks, "PaystackProvider", lambda: provider)

    patient = _patient(db)
    payment = _payment(db, patient)

    payload = {
        "event": "charge.success",
        "data": {"reference": payment.provider_reference},
    }
    body, signature = _signed_payload(payload, "test-secret")
    headers = {"x-paystack-signature": signature}

    first = client.post("/payments/webhooks/paystack", content=body, headers=headers)
    second = client.post("/payments/webhooks/paystack", content=body, headers=headers)

    assert first.status_code == 200
    assert second.status_code == 200
    assert provider.calls == 1

    db.refresh(payment)
    assert payment.status == "successful"


def test_paystack_webhook_ignores_unknown_payment_reference(client, db, monkeypatch):
    monkeypatch.setattr(webhooks, "PAYSTACK_SECRET_KEY", "test-secret")
    provider = FakePaystackProvider()
    monkeypatch.setattr(webhooks, "PaystackProvider", lambda: provider)

    body, signature = _signed_payload(
        {
            "event": "charge.success",
            "data": {"reference": "UNKNOWN-PAYMENT-REF"},
        },
        "test-secret",
    )

    response = client.post(
        "/payments/webhooks/paystack",
        content=body,
        headers={"x-paystack-signature": signature},
    )

    assert response.status_code == 200
    assert response.json() == {"status": "ignored"}
    assert provider.calls == 0


def test_paystack_webhook_ignores_other_events(client, db, monkeypatch):
    monkeypatch.setattr(webhooks, "PAYSTACK_SECRET_KEY", "test-secret")

    payload = {"event": "customeridentification.success", "data": {}}
    body, signature = _signed_payload(payload, "test-secret")

    response = client.post(
        "/payments/webhooks/paystack",
        content=body,
        headers={"x-paystack-signature": signature},
    )

    assert response.status_code == 200
    assert response.json() == {"status": "ignored"}
