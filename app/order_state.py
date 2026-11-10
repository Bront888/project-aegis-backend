ALLOWED_TRANSITIONS = {
    "pending": {
        "processing",
        "rejected",
    },
    "processing": {
        "ready_for_delivery",
    },
    "ready_for_delivery": {
        "out_for_delivery",
    },
    "out_for_delivery": {
        "delivered",
        "delivery_failed",
    },
    "delivered": set(),
    "delivery_failed": set(),
    "rejected": set(),
}

def is_valid_transition(current_status: str, target_status: str) -> bool:
    allowed_states = ALLOWED_TRANSITIONS.get(current_status, set())
    return target_status in allowed_states
