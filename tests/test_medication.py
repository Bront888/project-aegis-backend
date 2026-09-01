def medication_requires_prescription(medicine_name: str) -> bool:
    """
    Fail-safe medication safety policy.

    Until Aegis has an authoritative medication catalogue,
    every medication requires prescription review.
    """
    return True