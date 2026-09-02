from dataclasses import dataclass

from app.models import Payment
from app.payments.reconciliation import reconcile_payment


@dataclass
class FakeProviderResult:
    status: str
    provider_reference: str
    amount_kobo: int | None


class FakeProvider:
    def __init__(self, result):
        self.result = result
        self.verify_calls = 0

    def verify(self, provider_reference):
        self.verify_calls += 1
        return self.result


def make_payment(db, status="successful", reference="AEGIS-PAYMENT-1", amount=250000):
    payment = Payment(
        order_id=1,
        patient_id=1,
        amount_kobo=amount,
        currency="NGN",
        status=status,
        provider="paystack",
        provider_reference=reference,
    )
    db.add(payment)
    db.commit()
    db.refresh(payment)
    return payment


def test_reconciliation_reports_matching_payment_without_mutating(db):
    payment = make_payment(db)
    provider = FakeProvider(
        FakeProviderResult("successful", payment.provider_reference, payment.amount_kobo)
    )

    result = reconcile_payment(db, payment.provider_reference, provider)

    assert result.payment_id == payment.id
    assert result.reference_match is True
    assert result.amount_match is True
    assert result.status_match is True
    assert result.has_discrepancy is False
    assert payment.status == "successful"
    assert provider.verify_calls == 1


def test_reconciliation_detects_status_discrepancy_without_mutating(db):
    payment = make_payment(db, status="pending")
    provider = FakeProvider(
        FakeProviderResult("successful", payment.provider_reference, payment.amount_kobo)
    )

    result = reconcile_payment(db, payment.provider_reference, provider)

    assert result.status_match is False
    assert result.has_discrepancy is True
    assert payment.status == "pending"


def test_reconciliation_detects_amount_discrepancy_without_mutating(db):
    payment = make_payment(db)
    provider = FakeProvider(
        FakeProviderResult("successful", payment.provider_reference, payment.amount_kobo + 100)
    )

    result = reconcile_payment(db, payment.provider_reference, provider)

    assert result.reference_match is True
    assert result.amount_match is False
    assert result.has_discrepancy is True
    assert payment.amount_kobo == 250000


def test_reconciliation_detects_reference_discrepancy_without_mutating(db):
    payment = make_payment(db)
    provider = FakeProvider(
        FakeProviderResult("successful", "DIFFERENT-REFERENCE", payment.amount_kobo)
    )

    result = reconcile_payment(db, payment.provider_reference, provider)

    assert result.reference_match is False
    assert result.amount_match is True
    assert result.has_discrepancy is True
    assert payment.provider_reference == "AEGIS-PAYMENT-1"


def test_reconciliation_returns_none_for_unknown_payment(db):
    provider = FakeProvider(
        FakeProviderResult("successful", "UNKNOWN", 250000)
    )

    result = reconcile_payment(db, "UNKNOWN", provider)

    assert result is None
    assert provider.verify_calls == 0
