"""Admin two-step sign-in logic (TOTP + recovery codes).

Security properties
- Enrolled admins get no tokens from the password step, only a short
  challenge token that is useless on the API.
- Wrong codes are counted per account; 5 failures lock it for 15 minutes.
- A TOTP code can be used once (time-step replay guard); recovery codes are
  single use and stored only as keyed hashes.
- The TOTP secret is encrypted at rest and shown to the admin only once.
"""

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app import config, totp
from app.models import AdminRecoveryCode, AdminTotp, User
from app.security import (
    ALGORITHM,
    SECRET_KEY,
    create_access_token,
    create_refresh_token,
    password_version,
)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_record(db: Session, user: User) -> AdminTotp | None:
    return db.query(AdminTotp).filter(AdminTotp.user_id == user.id).first()


def is_enrolled(db: Session, user: User) -> bool:
    record = get_record(db, user)
    return record is not None and record.enabled


# ---- tokens ----

def full_tokens(user: User) -> dict:
    data = {"sub": user.email, "role": user.role, "mfa": True, "pv": password_version(user)}
    return {
        "access_token": create_access_token(data={"sub": user.email, "role": user.role, "mfa": True}),
        "refresh_token": create_refresh_token(data=data),
        "token_type": "bearer",
    }


def setup_token(user: User) -> str:
    return create_access_token(
        data={"sub": user.email, "role": user.role, "mfa_setup": True},
        expires_delta=timedelta(minutes=config.ADMIN_2FA_SETUP_TOKEN_MINUTES),
    )


def make_challenge(user: User) -> str:
    claims = {
        "sub": user.email,
        "role": user.role,
        "pv": password_version(user),
        "type": "2fa_challenge",
        "jti": secrets.token_hex(8),
        "exp": datetime.now(timezone.utc) + timedelta(seconds=config.ADMIN_2FA_CHALLENGE_SECONDS),
    }
    return jwt.encode(claims, SECRET_KEY, algorithm=ALGORITHM)


def user_from_challenge(db: Session, challenge: str) -> User:
    bad = HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in again")
    try:
        claims = jwt.decode(challenge, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise bad
    if claims.get("type") != "2fa_challenge":
        raise bad
    user = db.query(User).filter(User.email == claims.get("sub")).first()
    if user is None or user.role != "admin" or claims.get("pv") != password_version(user):
        raise bad
    return user


# ---- attempt accounting ----

def ensure_not_locked(record: AdminTotp) -> None:
    if record.locked_until is not None and record.locked_until > _now():
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts")


def register_failure(db: Session, record: AdminTotp) -> None:
    record.failed_attempts = (record.failed_attempts or 0) + 1
    if record.failed_attempts >= config.ADMIN_2FA_MAX_FAILURES:
        record.locked_until = _now() + timedelta(minutes=config.ADMIN_2FA_LOCK_MINUTES)
        record.failed_attempts = 0
    db.commit()


def register_success(record: AdminTotp) -> None:
    record.failed_attempts = 0
    record.locked_until = None


# ---- checking a submitted code ----

def check_totp(record: AdminTotp, code: str) -> bool:
    secret = totp.decrypt_secret(record.secret_encrypted)
    step = totp.verify_code(secret, code.strip(), record.last_step or 0)
    if step is None:
        return False
    record.last_step = step
    return True


def check_recovery(db: Session, user: User, code: str) -> bool:
    normalized = totp.normalize_recovery_code(code)
    if normalized is None:
        return False
    row = (
        db.query(AdminRecoveryCode)
        .filter(
            AdminRecoveryCode.user_id == user.id,
            AdminRecoveryCode.code_hash == totp.hash_recovery_code(normalized),
            AdminRecoveryCode.used_at.is_(None),
        )
        .first()
    )
    if row is None:
        return False
    row.used_at = _now()
    return True


def verify_submitted_code(db: Session, user: User, record: AdminTotp, code: str) -> str | None:
    """Return 'totp' or 'recovery' on success, None on failure (and count it)."""
    ensure_not_locked(record)
    kind = None
    if check_totp(record, code):
        kind = "totp"
    elif check_recovery(db, user, code):
        kind = "recovery"
    if kind is None:
        register_failure(db, record)
        return None
    register_success(record)
    return kind


# ---- recovery codes ----

def replace_recovery_codes(db: Session, user: User) -> list[str]:
    db.query(AdminRecoveryCode).filter(AdminRecoveryCode.user_id == user.id).delete()
    codes = totp.new_recovery_codes()
    for code in codes:
        db.add(AdminRecoveryCode(user_id=user.id, code_hash=totp.hash_recovery_code(code)))
    return codes


def recovery_remaining(db: Session, user: User) -> int:
    return (
        db.query(AdminRecoveryCode)
        .filter(AdminRecoveryCode.user_id == user.id, AdminRecoveryCode.used_at.is_(None))
        .count()
    )
