ALLOWED_VERIFICATION_STATUSES = {"pending", "verified", "rejected"}


def is_valid_verification_transition(current_status: str, target_status: str) -> bool:
    return (
        current_status == "pending"
        and target_status in {"verified", "rejected"}
    )
