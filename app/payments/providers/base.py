from dataclasses import dataclass
from typing import Protocol


class PaymentProviderError(RuntimeError):
    """Raised when a payment provider cannot complete an API operation."""


@dataclass(frozen=True)
class PaymentIntent:
    amount_kobo: int
    currency: str
    customer_email: str
    reference: str
    # Split to the pharmacy's Paystack subaccount (#3 section 4). The main
    # account keeps `transaction_charge_kobo` (commission + fees) and bears
    # the Paystack fee.
    subaccount_code: str | None = None
    transaction_charge_kobo: int | None = None


@dataclass(frozen=True)
class ProviderResult:
    status: str
    provider_reference: str
    amount_kobo: int | None = None
    authorization_url: str | None = None
    access_code: str | None = None
    raw_status: str | None = None


class PaymentProvider(Protocol):
    def initialize(self, intent: PaymentIntent) -> ProviderResult:
        """Initialize a payment using the provider's API."""
        ...

    def verify(self, provider_reference: str) -> ProviderResult:
        """Verify a payment using the provider's API."""
        ...
