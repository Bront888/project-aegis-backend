import httpx
import pytest

from app.payments.providers.base import PaymentIntent, PaymentProviderError
from app.payments.providers.paystack import PaystackProvider


def make_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def intent():
    return PaymentIntent(
        amount_kobo=250000,
        currency="NGN",
        customer_email="patient@example.com",
        reference="AEGIS-ORDER-1",
    )


def test_initialize_normalizes_invalid_json():
    def handler(request: httpx.Request):
        return httpx.Response(200, content=b"not-json")

    provider = PaystackProvider(client=make_client(handler))

    with pytest.raises(PaymentProviderError, match="invalid JSON"):
        provider.initialize(intent())


def test_initialize_rejects_non_object_payload():
    def handler(request: httpx.Request):
        return httpx.Response(200, json=["unexpected"])

    provider = PaystackProvider(client=make_client(handler))

    with pytest.raises(PaymentProviderError, match="invalid payload"):
        provider.initialize(intent())


def test_initialize_rejects_incomplete_checkout_data():
    def handler(request: httpx.Request):
        return httpx.Response(
            200,
            json={
                "status": True,
                "data": {
                    "reference": "AEGIS-ORDER-1",
                    "authorization_url": "https://checkout.paystack.com/test",
                },
            },
        )

    provider = PaystackProvider(client=make_client(handler))

    with pytest.raises(PaymentProviderError, match="missing access code"):
        provider.initialize(intent())


def test_verify_normalizes_invalid_json():
    def handler(request: httpx.Request):
        return httpx.Response(200, content=b"not-json")

    provider = PaystackProvider(client=make_client(handler))

    with pytest.raises(PaymentProviderError, match="invalid JSON"):
        provider.verify("AEGIS-ORDER-1")


def test_verify_rejects_non_object_data():
    def handler(request: httpx.Request):
        return httpx.Response(
            200,
            json={"status": True, "data": ["unexpected"]},
        )

    provider = PaystackProvider(client=make_client(handler))

    with pytest.raises(PaymentProviderError, match="invalid data"):
        provider.verify("AEGIS-ORDER-1")


def test_verify_rejects_non_integer_amount():
    def handler(request: httpx.Request):
        return httpx.Response(
            200,
            json={
                "status": True,
                "data": {
                    "status": "success",
                    "amount": "250000",
                    "reference": "AEGIS-ORDER-1",
                },
            },
        )

    provider = PaystackProvider(client=make_client(handler))

    with pytest.raises(PaymentProviderError, match="invalid amount"):
        provider.verify("AEGIS-ORDER-1")
