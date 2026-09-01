PRESCRIPTION_REQUIRED_MEDICATIONS = {
    # Provisional MVP classification.
    # Expand only from an authoritative medication source.
}


OVER_THE_COUNTER_MEDICATIONS = {
    # Provisional MVP classification.
}


def medication_requires_prescription(medicine_name: str) -> bool:
    normalized_name = medicine_name.strip().lower()

    if normalized_name in OVER_THE_COUNTER_MEDICATIONS:
        return False

    if normalized_name in PRESCRIPTION_REQUIRED_MEDICATIONS:
        return True

    # Fail-safe: unknown medications require prescription review.
    return True
