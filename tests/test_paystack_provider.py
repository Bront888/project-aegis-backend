import httpx
import pytest

from app.payments.providers.base import PaymentIntent
from app.payments.providers.paystack import PaystackProvider


def make_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_paystack_initialize_returns_provider_result():
    def handler(request: httpx.Request):
        assert request.method == "POST"
        assert str(request.url) == "https://api.paystack.co/transaction/initialize"
        assert request.headers["Authorization"] == "Bearer "
        assert request.json() == {
            "amount": 250000,
            "currency": "NGN",
            "email": "patient@example.com",
            "reference": "AEGIS-ORDER-1",
        }
        return httpx.Response(
            200,
            json={
                "status": True,
                "message": "Authorization URL created",
                "data": {
                    "authorization_url": "https://checkout.paystack.com/test",
                    "access_code": "test_access_code",
                    "reference": "AEGIS-ORDER-1",
                },
            },
        )

    provider = PaystackProvider(client=make_client(handler))

    result = provider.initialize(
        PaymentIntent(
            amount_kobo=250000,
            currency="NGN",
            customer_email="patient@example.com",
            reference="AEGIS-ORDER-1",
        )
    )

    assert result.status == "pending"
    assert result.provider_reference == "AEGIS-ORDER-1"
    assert result.authorization_url == "https://checkout.paystack.com/test"
    assert result.access_code == "test_access_code"


def test_paystack_initialize_raises_for_provider_error():
    def handler(request: httpx.Request):
        return httpx.Response(
            400,
            json={
                "status": False,
                "message": "Duplicate reference",
            },
        )

    provider = PaystackProvider(client=make_client(handler))

    with pytest.raises(httpx.HTTPStatusError):
        provider.initialize(
            PaymentIntent(
                amount_kobo=250000,
                currency="NGN",
                customer_email="patient@example.com",
                reference="AEGIS-ORDER-1",
            )
        )


def test_paystack_initialize_rejects_success_response_without_reference():
    def handler(request: httpx.Request):
        return httpx.Response(
            200,
            json={
                "status": True,
                "message": "Authorization URL created",
                "data": {
                    "authorization_url": "https://checkout.paystack.com/test",
                    "access_code": "test_access_code",
                },
            },
        )

    provider = PaystackProvider(client=make_client(handler))

    with pytest.raises(RuntimeError, match="missing transaction reference"):
        provider.initialize(
            PaymentIntent(
                amount_kobo=250000,
                currency="NGN",
                customer_email="patient@example.com",
                reference="AEGIS-ORDER-1",
            )
        )


def test_paystack_initialize_rejects_unsuccessful_provider_payload():
    def handler(request: httpx.Request):
        return httpx.Response(
            200,
            json={
                "status": False,
                "message": "Invalid request",
            },
        )

    provider = PaystackProvider(client=make_client(handler))

    with pytest.raises(RuntimeError, match="Invalid request"):
        provider.initialize(
            PaymentIntent(
                amount_kobo=250000,
                currency="NGN",
                customer_email="patient@example.com",
                reference="AEGIS-ORDER-1",
            )
        )
