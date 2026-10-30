import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app import config
from app.email_service import send_email
from app.models import PasswordResetCode, User
from app.security import hash_password

MAX_ATTEMPTS = 5
MAX_REQUESTS_PER_HOUR = 3


def _now() -> datetime:
    # Stored naive-UTC to match the other DateTime columns.
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _hash_code(user_id: int, code: str) -> str:
    message = f"{user_id}:{code}".encode()
    return hmac.new(config.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


def request_reset(db: Session, email: str) -> None:
    """Create and email a code. Silent for unknown emails / throttled users."""
    user = db.query(User).filter(User.email == email.strip()).first()
    if user is None:
        return

    hour_ago = _now() - timedelta(hours=1)
    recent = (
        db.query(PasswordResetCode)
        .filter(PasswordResetCode.user_id == user.id, PasswordResetCode.created_at > hour_ago)
        .count()
    )
    if recent >= MAX_REQUESTS_PER_HOUR:
        return

    # A new request invalidates any earlier unused codes.
    db.query(PasswordResetCode).filter(
        PasswordResetCode.user_id == user.id, PasswordResetCode.used_at.is_(None)
    ).update({"used_at": _now()})

    code = f"{secrets.randbelow(1_000_000):06d}"
    db.add(
        PasswordResetCode(
            user_id=user.id,
            code_hash=_hash_code(user.id, code),
            expires_at=_now() + timedelta(minutes=config.PASSWORD_RESET_CODE_MINUTES),
            created_at=_now(),
        )
    )
    db.commit()

    send_email(
        user.email,
        "Your OSBRONT password reset code",
        f"Your OSBRONT password reset code is {code}.\n"
        f"It expires in {config.PASSWORD_RESET_CODE_MINUTES} minutes.\n"
        "If you did not ask for this, you can ignore this email.",
    )


def reset_password(db: Session, email: str, code: str, new_password: str) -> bool:
    """True if the password was changed; False for any invalid/expired code."""
    user = db.query(User).filter(User.email == email.strip()).first()
    if user is None:
        return False

    record = (
        db.query(PasswordResetCode)
        .filter(PasswordResetCode.user_id == user.id, PasswordResetCode.used_at.is_(None))
        .order_by(PasswordResetCode.id.desc())
        .first()
    )
    if record is None or record.expires_at < _now() or record.attempts >= MAX_ATTEMPTS:
        return False

    record.attempts += 1
    if not hmac.compare_digest(record.code_hash, _hash_code(user.id, code.strip())):
        db.commit()
        return False

    user.hashed_password = hash_password(new_password)
    record.used_at = _now()
    db.commit()
    return True
