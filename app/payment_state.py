ALLOWED_PAYMENT_TRANSITIONS = {
    "pending": {"processing", "cancelled"},
    "processing": {"successful", "failed", "cancelled"},
    "successful": set(),
    "failed": set(),
    "cancelled": set(),
}


def is_valid_payment_transition(current_status: str, target_status: str) -> bool:
    return target_status in ALLOWED_PAYMENT_TRANSITIONS.get(current_status, set())
