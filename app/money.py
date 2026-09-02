from decimal import Decimal, InvalidOperation


def naira_to_kobo(amount: Decimal) -> int:
    """Convert a naira amount to integer kobo without floating-point arithmetic."""
    try:
        value = Decimal(amount)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Invalid naira amount") from exc

    if value <= 0:
        raise ValueError("Amount must be greater than zero")

    if value.as_tuple().exponent < -2:
        raise ValueError("Amount cannot have more than two decimal places")

    kobo = value * Decimal("100")
    if kobo != kobo.to_integral_value():
        raise ValueError("Amount must convert to whole kobo")

    return int(kobo)
