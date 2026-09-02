import httpx
import pytest

from app.config import PAYSTACK_SECRET_KEY
from app.payments.providers.base import PaymentIntent, PaymentProviderError
from app.payments.providers.paystack import PaystackProvider


def make_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_paystack_initialize_returns_provider_result():
    def handler(request: httpx.Request):
        assert request.method == "POST"
        assert str(request.url) == "https://api.paystack.co/transaction/initialize"
        assert request.headers["Authorization"] == f"Bearer {PAYSTACK_SECRET_KEY}"
        assert request.content == b'{"amount":250000,"currency":"NGN","email":"patient@example.com","reference":"AEGIS-ORDER-1"}'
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


def test_paystack_initialize_normalizes_http_error():
    def handler(request: httpx.Request):
        return httpx.Response(
            400,
            json={
                "status": False,
                "message": "Duplicate reference",
            },
        )

    provider = PaystackProvider(client=make_client(handler))

    with pytest.raises(PaymentProviderError, match="Paystack initialization request failed"):
        provider.initialize(
            PaymentIntent(
                amount_kobo=250000,
                currency="NGN",
                customer_email="patient@example.com",
                reference="AEGIS-ORDER-1",
            )
        )


def test_paystack_initialize_normalizes_network_error():
    def handler(request: httpx.Request):
        raise httpx.ConnectError("connection failed", request=request)

    provider = PaystackProvider(client=make_client(handler))

    with pytest.raises(PaymentProviderError, match="Paystack initialization request failed"):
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

    with pytest.raises(PaymentProviderError, match="missing transaction reference"):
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

    with pytest.raises(PaymentProviderError, match="Invalid request"):
        provider.initialize(
            PaymentIntent(
                amount_kobo=250000,
                currency="NGN",
                customer_email="patient@example.com",
                reference="AEGIS-ORDER-1",
            )
        )


def test_paystack_verify_returns_domain_result():
    def handler(request: httpx.Request):
        assert request.method == "GET"
        assert str(request.url) == "https://api.paystack.co/transaction/verify/AEGIS-ORDER-1"
        assert request.headers["Authorization"] == f"Bearer {PAYSTACK_SECRET_KEY}"
        return httpx.Response(
            200,
            json={
                "status": True,
                "message": "Verification successful",
                "data": {
                    "status": "success",
                    "amount": 250000,
                    "reference": "AEGIS-ORDER-1",
                },
            },
        )

    provider = PaystackProvider(client=make_client(handler))

    result = provider.verify("AEGIS-ORDER-1")

    assert result.status == "successful"
    assert result.raw_status == "success"
    assert result.provider_reference == "AEGIS-ORDER-1"
    assert result.amount_kobo == 250000


def test_paystack_verify_normalizes_http_error():
    def handler(request: httpx.Request):
        return httpx.Response(500, json={"status": False, "message": "Server error"})

    provider = PaystackProvider(client=make_client(handler))

    with pytest.raises(PaymentProviderError, match="Paystack verification request failed"):
        provider.verify("AEGIS-ORDER-1")


def test_paystack_verify_normalizes_network_error():
    def handler(request: httpx.Request):
        raise httpx.ConnectTimeout("timed out", request=request)

    provider = PaystackProvider(client=make_client(handler))

    with pytest.raises(PaymentProviderError, match="Paystack verification request failed"):
        provider.verify("AEGIS-ORDER-1")


def test_paystack_verify_maps_processing_status():
    def handler(request: httpx.Request):
        return httpx.Response(
            200,
            json={
                "status": True,
                "data": {
                    "status": "processing",
                    "amount": 250000,
                    "reference": "AEGIS-ORDER-1",
                },
            },
        )

    provider = PaystackProvider(client=make_client(handler))

    result = provider.verify("AEGIS-ORDER-1")

    assert result.status == "processing"
    assert result.raw_status == "processing"


def test_paystack_verify_rejects_unknown_status():
    def handler(request: httpx.Request):
        return httpx.Response(
            200,
            json={
                "status": True,
                "data": {
                    "status": "unknown_status",
                    "amount": 250000,
                    "reference": "AEGIS-ORDER-1",
                },
            },
        )

    provider = PaystackProvider(client=make_client(handler))

    with pytest.raises(PaymentProviderError, match="Unsupported Paystack transaction status"):
        provider.verify("AEGIS-ORDER-1")


def test_paystack_verify_rejects_missing_reference():
    def handler(request: httpx.Request):
        return httpx.Response(
            200,
            json={
                "status": True,
                "data": {
                    "status": "success",
                    "amount": 250000,
                },
            },
        )

    provider = PaystackProvider(client=make_client(handler))

    with pytest.raises(PaymentProviderError, match="missing transaction reference"):
        provider.verify("AEGIS-ORDER-1")
