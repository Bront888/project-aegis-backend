from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


KOBO_PER_NAIRA = 100


def naira_to_kobo(amount: int | float | str | Decimal) -> int:
    """Convert a client-facing NGN amount to integer kobo exactly once."""
    try:
        value = Decimal(str(amount))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("Invalid naira amount") from exc

    if value <= 0:
        raise ValueError("Amount must be greater than zero")

    kobo = (value * KOBO_PER_NAIRA).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    if value.as_tuple().exponent < -2:
        raise ValueError("Amount cannot have fractions smaller than one kobo")

    return int(kobo)
