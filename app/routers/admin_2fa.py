"""Admin two-step sign-in: enrolment and management (authenticator app)."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app import config, totp, twofa
from app.audit import log_admin_action
from app.dependencies import get_db
from app.models import AdminRecoveryCode, AdminTotp, User
from app.schemas import (
    RecoveryCodesResponse,
    TwoFactorCode,
    TwoFactorEnableResponse,
    TwoFactorPasswordCode,
    TwoFactorSetupResponse,
    TwoFactorStatus,
)
from app.security import get_current_admin_for_2fa, verify_password

router = APIRouter(prefix="/admin/2fa", tags=["Admin Two-Step Sign-In"])


@router.get("/status", response_model=TwoFactorStatus)
def two_factor_status(
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_for_2fa),
):
    return TwoFactorStatus(
        enabled=twofa.is_enrolled(db, admin),
        recovery_codes_remaining=twofa.recovery_remaining(db, admin),
    )


@router.post("/setup", response_model=TwoFactorSetupResponse)
def begin_setup(
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_for_2fa),
):
    record = twofa.get_record(db, admin)
    if record is not None and record.enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "Two-step sign-in is already enabled")
    secret = totp.new_secret()
    encrypted = totp.encrypt_secret(secret)
    if record is None:
        db.add(AdminTotp(user_id=admin.id, secret_encrypted=encrypted, enabled=False))
    else:  # an unfinished enrolment is replaced
        record.secret_encrypted = encrypted
        record.failed_attempts = 0
    db.commit()
    return TwoFactorSetupResponse(
        secret=secret,
        otpauth_uri=totp.otpauth_uri(secret, admin.email),
        issuer=totp.ISSUER,
    )


@router.post("/enable", response_model=TwoFactorEnableResponse)
def enable(
    payload: TwoFactorCode,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_for_2fa),
):
    record = twofa.get_record(db, admin)
    if record is None or record.enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "Start setup first")
    twofa.ensure_not_locked(record)
    if not twofa.check_totp(record, payload.code):
        twofa.register_failure(db, record)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid code")
    twofa.register_success(record)
    record.enabled = True
    record.enabled_at = twofa._now()
    codes = twofa.replace_recovery_codes(db, admin)
    log_admin_action(db, admin, "admin.2fa.enabled", target_type="admin", target_id=admin.id,
                     summary="Two-step sign-in enabled", request=request)
    db.commit()
    return TwoFactorEnableResponse(recovery_codes=codes, **twofa.full_tokens(admin))


def _confirm_password_and_code(db: Session, admin: User, password: str, code: str) -> AdminTotp:
    record = twofa.get_record(db, admin)
    if record is None or not record.enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "Two-step sign-in is not enabled")
    if not verify_password(password, admin.hashed_password):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid password")
    if twofa.verify_submitted_code(db, admin, record, code) is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid code")
    return record


@router.post("/recovery-codes/regenerate", response_model=RecoveryCodesResponse)
def regenerate_recovery_codes(
    payload: TwoFactorPasswordCode,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_for_2fa),
):
    _confirm_password_and_code(db, admin, payload.password, payload.code)
    codes = twofa.replace_recovery_codes(db, admin)
    log_admin_action(db, admin, "admin.2fa.recovery_codes_regenerated", target_type="admin",
                     target_id=admin.id, summary="Recovery codes regenerated", request=request)
    db.commit()
    return RecoveryCodesResponse(recovery_codes=codes)


@router.post("/disable")
def disable(
    payload: TwoFactorPasswordCode,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_for_2fa),
):
    if config.ADMIN_2FA_REQUIRED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Two-step sign-in is required")
    record = _confirm_password_and_code(db, admin, payload.password, payload.code)
    db.delete(record)
    db.query(AdminRecoveryCode).filter(AdminRecoveryCode.user_id == admin.id).delete()
    log_admin_action(db, admin, "admin.2fa.disabled", target_type="admin", target_id=admin.id,
                     summary="Two-step sign-in disabled", request=request)
    db.commit()
    return {"message": "Two-step sign-in disabled"}
