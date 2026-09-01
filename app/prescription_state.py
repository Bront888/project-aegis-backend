ALLOWED_PRESCRIPTION_TRANSITIONS = {
    "pending_review": {"approved", "rejected"},
    "approved": set(),
    "rejected": set(),
}


def is_valid_prescription_transition(current_status: str, target_status: str) -> bool:
    return target_status in ALLOWED_PRESCRIPTION_TRANSITIONS.get(current_status, set())
