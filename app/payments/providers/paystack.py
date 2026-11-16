import httpx

from app.config import PAYSTACK_SECRET_KEY
from app import config as _config


def _callback_url() -> str | None:
    return _config.PAYSTACK_CALLBACK_URL or None
from app.payments.providers.base import PaymentIntent, PaymentProviderError, ProviderResult


PAYSTACK_BASE_URL = "https://api.paystack.co"
PAYSTACK_TIMEOUT_SECONDS = 10.0


def _json_object(response: httpx.Response, operation: str) -> dict:
    try:
        payload = response.json()
    except (ValueError, TypeError) as exc:
        raise PaymentProviderError(
            f"Paystack {operation} returned invalid JSON"
        ) from exc

    if not isinstance(payload, dict):
        raise PaymentProviderError(
            f"Paystack {operation} returned an invalid payload"
        )

    return payload


class PaystackProvider:
    def __init__(self, client: httpx.Client | None = None):
        self.client = client or httpx.Client(timeout=PAYSTACK_TIMEOUT_SECONDS)

    def initialize(self, intent: PaymentIntent) -> ProviderResult:
        try:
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
                    # Server-set return page (never from the client, so no open redirect).
                    **({"callback_url": _callback_url()} if _callback_url() else {}),
                    **({"subaccount": intent.subaccount_code,
                        "transaction_charge": intent.transaction_charge_kobo,
                        "bearer": "account"} if intent.subaccount_code else {}),
                },
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise PaymentProviderError("Paystack initialization request failed") from exc

        payload = _json_object(response, "initialization")

        if not payload.get("status"):
            message = payload.get("message")
            raise PaymentProviderError(
                message if isinstance(message, str) else "Paystack initialization failed"
            )

        data = payload.get("data")
        if not isinstance(data, dict):
            raise PaymentProviderError("Paystack initialization returned invalid data")

        provider_reference = data.get("reference")
        if not isinstance(provider_reference, str) or not provider_reference:
            raise PaymentProviderError("Paystack response missing transaction reference")

        if provider_reference != intent.reference:
            raise PaymentProviderError("Paystack response reference mismatch")

        authorization_url = data.get("authorization_url")
        access_code = data.get("access_code")
        if not isinstance(authorization_url, str) or not authorization_url:
            raise PaymentProviderError("Paystack response missing authorization URL")
        if not isinstance(access_code, str) or not access_code:
            raise PaymentProviderError("Paystack response missing access code")

        return ProviderResult(
            status="pending",
            provider_reference=provider_reference,
            authorization_url=authorization_url,
            access_code=access_code,
        )

    def verify(self, provider_reference: str) -> ProviderResult:
        try:
            response = self.client.get(
                f"{PAYSTACK_BASE_URL}/transaction/verify/{provider_reference}",
                headers={
                    "Authorization": f"Bearer {PAYSTACK_SECRET_KEY}",
                },
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise PaymentProviderError("Paystack verification request failed") from exc

        payload = _json_object(response, "verification")

        if not payload.get("status"):
            message = payload.get("message")
            raise PaymentProviderError(
                message if isinstance(message, str) else "Paystack verification failed"
            )

        data = payload.get("data")
        if not isinstance(data, dict):
            raise PaymentProviderError("Paystack verification returned invalid data")

        returned_reference = data.get("reference")
        if not isinstance(returned_reference, str) or not returned_reference:
            raise PaymentProviderError("Paystack response missing transaction reference")

        raw_status = data.get("status")
        if not isinstance(raw_status, str):
            raise PaymentProviderError("Paystack response missing transaction status")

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
            raise PaymentProviderError(
                f"Unsupported Paystack transaction status: {raw_status}"
            )

        amount_kobo = data.get("amount")
        if amount_kobo is not None and not isinstance(amount_kobo, int):
            raise PaymentProviderError("Paystack response returned an invalid amount")

        return ProviderResult(
            status=domain_status,
            provider_reference=returned_reference,
            amount_kobo=amount_kobo,
            raw_status=raw_status,
        )
