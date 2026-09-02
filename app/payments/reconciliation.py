from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models import Payment
from app.payments.providers.base import PaymentProvider


@dataclass(frozen=True)
class ReconciliationResult:
    payment_id: int
    provider_reference: str
    local_status: str
    provider_status: str
    local_amount_kobo: int
    provider_amount_kobo: int | None
    reference_match: bool
    amount_match: bool
    status_match: bool

    @property
    def has_discrepancy(self) -> bool:
        return not (
            self.reference_match
            and self.amount_match
            and self.status_match
        )


def reconcile_payment(
    db: Session,
    provider_reference: str,
    provider: PaymentProvider,
):
    payment = (
        db.query(Payment)
        .filter(Payment.provider_reference == provider_reference)
        .first()
    )

    if payment is None:
        return None

    result = provider.verify(provider_reference)

    return ReconciliationResult(
        payment_id=payment.id,
        provider_reference=provider_reference,
        local_status=payment.status,
        provider_status=result.status,
        local_amount_kobo=payment.amount_kobo,
        provider_amount_kobo=result.amount_kobo,
        reference_match=result.provider_reference == provider_reference,
        amount_match=result.amount_kobo == payment.amount_kobo,
        status_match=result.status == payment.status,
    )
