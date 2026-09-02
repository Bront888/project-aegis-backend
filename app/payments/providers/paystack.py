import httpx

from app.config import PAYSTACK_SECRET_KEY
from app.payments.providers.base import PaymentIntent, ProviderResult


PAYSTACK_BASE_URL = "https://api.paystack.co"
PAYSTACK_TIMEOUT_SECONDS = 10.0


class PaystackProvider:
    def __init__(self, client: httpx.Client | None = None):
        self.client = client or httpx.Client(timeout=PAYSTACK_TIMEOUT_SECONDS)

    def initialize(self, intent: PaymentIntent) -> ProviderResult:
        response = self.client.post(
            f"{PAYSTACK_BASE_URL}/transaction/initialize",
            headers={
                "Authorization": f"Bearer {PAYSTACK_SECRET_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "amount": intent.amount_kobo,
                "currency": intent.currency,
                "email": intent.customer_email,
                "reference": intent.reference,
            },
        )

        response.raise_for_status()
        payload = response.json()

        if not payload.get("status"):
            raise RuntimeError(payload.get("message", "Paystack initialization failed"))

        data = payload.get("data") or {}
        provider_reference = data.get("reference")
        if not provider_reference:
            raise RuntimeError("Paystack response missing transaction reference")

        return ProviderResult(
            status="pending",
            provider_reference=provider_reference,
            authorization_url=data.get("authorization_url"),
            access_code=data.get("access_code"),
        )

    def verify(self, provider_reference: str) -> ProviderResult:
        response = self.client.get(
            f"{PAYSTACK_BASE_URL}/transaction/verify/{provider_reference}",
            headers={
                "Authorization": f"Bearer {PAYSTACK_SECRET_KEY}",
            },
        )

        response.raise_for_status()
        payload = response.json()

        if not payload.get("status"):
            raise RuntimeError(payload.get("message", "Paystack verification failed"))

        data = payload.get("data") or {}
        returned_reference = data.get("reference")
        if not returned_reference:
            raise RuntimeError("Paystack response missing transaction reference")

        raw_status = data.get("status")
        status_mapping = {
            "success": "successful",
            "failed": "failed",
            "pending": "processing",
            "ongoing": "processing",
            "processing": "processing",
            "queued": "processing",
            "abandoned": "failed",
            "reversed": "failed",
        }
        domain_status = status_mapping.get(raw_status)
        if domain_status is None:
            raise RuntimeError(f"Unsupported Paystack transaction status: {raw_status}")

        return ProviderResult(
            status=domain_status,
            provider_reference=returned_reference,
            amount_kobo=data.get("amount"),
            raw_status=raw_status,
        )
