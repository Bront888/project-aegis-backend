"""Server-side order pricing. Pure functions, integer kobo only."""

from dataclasses import dataclass

from app import config


@dataclass(frozen=True)
class Fees:
    subtotal_kobo: int
    service_fee_kobo: int
    delivery_fee_kobo: int
    total_kobo: int
    commission_kobo: int
    pharmacy_payout_kobo: int
    courier_payout_kobo: int


def service_fee_kobo(subtotal_kobo: int) -> int:
    """base + step * floor(subtotal / step_size), all from config."""
    if subtotal_kobo < 0:
        raise ValueError("subtotal cannot be negative")
    return (
        config.SERVICE_FEE_BASE_KOBO
        + config.SERVICE_FEE_STEP_KOBO
        * (subtotal_kobo // config.SERVICE_FEE_STEP_SIZE_KOBO)
    )


def compute_fees(subtotal_kobo: int, commission_bps: int | None = None) -> Fees:
    bps = config.COMMISSION_DEFAULT_BPS if commission_bps is None else commission_bps
    if not 0 <= bps <= 10_000:
        raise ValueError("commission rate out of range")
    service = service_fee_kobo(subtotal_kobo)
    delivery = config.DELIVERY_FEE_KOBO
    # Commission is taken on the medicines only; floor so the pharmacy is
    # never short-changed by rounding.
    commission = subtotal_kobo * bps // 10_000
    return Fees(
        subtotal_kobo=subtotal_kobo,
        service_fee_kobo=service,
        delivery_fee_kobo=delivery,
        total_kobo=subtotal_kobo + service + delivery,
        commission_kobo=commission,
        pharmacy_payout_kobo=subtotal_kobo - commission,
        courier_payout_kobo=config.COURIER_DELIVERY_SHARE_KOBO,
    )
