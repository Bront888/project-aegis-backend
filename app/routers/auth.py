import time
from collections import defaultdict, deque

from app.prelaunch import admin_only_refusal
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app import config, password_reset, twofa
from app.audit import log_admin_action
from app.dependencies import get_db
from app.models import User
from app.schemas import (
    LoginResponse,
    TwoFactorVerify,
    ForgotPasswordRequest,
    MessageOnly,
    RefreshRequest,
    RefreshResponse,
    ResetPasswordRequest,
)
from app.security import (
    create_access_token,
    create_refresh_token,
    decode_access_token,
    password_version,
)

router = APIRouter(prefix="/auth", tags=["Auth"])

# Per-process, per-IP throttle for the unauthenticated recovery endpoints.
_WINDOW_SECONDS = 600
_MAX_PER_WINDOW = 20
_hits: dict[str, deque] = defaultdict(deque)


def _throttle(request: Request) -> None:
    ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    hits = _hits[ip]
    while hits and now - hits[0] > _WINDOW_SECONDS:
        hits.popleft()
    if len(hits) >= _MAX_PER_WINDOW:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests, try again later")
    hits.append(now)


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired refresh token",
        headers={"WWW-Authenticate": "Bearer"},
    )


@router.post("/refresh", response_model=RefreshResponse)
def refresh_session(payload: RefreshRequest, db: Session = Depends(get_db)):
    claims = decode_access_token(payload.refresh_token)

    if claims.get("type") != "refresh":
        raise _unauthorized()

    user = db.query(User).filter(User.email == claims.get("sub")).first()
    if user is None or user.role != claims.get("role") or admin_only_refusal(user.role):
        raise _unauthorized()
    # A password change/reset invalidates all earlier refresh tokens.
    if claims.get("pv") != password_version(user):
        raise _unauthorized()

    if user.role == "admin" and config.ADMIN_2FA_REQUIRED:
        # An admin session must have passed the second step to be renewed.
        if claims.get("mfa") is not True:
            raise _unauthorized()
        return RefreshResponse(**{k: v for k, v in twofa.full_tokens(user).items()})

    data = {"sub": user.email, "role": user.role, "pv": password_version(user)}
    return RefreshResponse(
        access_token=create_access_token(data=data),
        refresh_token=create_refresh_token(data=data),
    )


@router.post("/forgot-password", response_model=MessageOnly)
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    _throttle(request)
    password_reset.request_reset(db, payload.email)
    # Same answer whether or not the account exists.
    return MessageOnly(message="If that email is registered, a reset code has been sent.")


@router.post("/reset-password", response_model=MessageOnly)
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    _throttle(request)
    if not password_reset.reset_password(db, payload.email, payload.code, payload.new_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired code")
    return MessageOnly(message="Password updated. You can now sign in.")


@router.post("/2fa/verify", response_model=LoginResponse)
def verify_second_step(
    payload: TwoFactorVerify,
    request: Request,
    db: Session = Depends(get_db),
):
    """Step two of an admin sign-in: challenge token + app or recovery code."""
    _throttle(request)
    user = twofa.user_from_challenge(db, payload.challenge_token)
    record = twofa.get_record(db, user)
    if record is None or not record.enabled:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in again")

    kind = twofa.verify_submitted_code(db, user, record, payload.code)
    if kind is None:
        log_admin_action(db, user, "admin.login.failed", target_type="admin", target_id=user.id,
                         summary="Wrong two-step code", request=request)
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid code")

    if kind == "recovery":
        log_admin_action(db, user, "admin.2fa.recovery_code_used", target_type="admin",
                         target_id=user.id, summary="Recovery code used", request=request)
    log_admin_action(db, user, "admin.login.success", target_type="admin", target_id=user.id,
                     summary="Signed in with two-step code", request=request)
    db.commit()

    from app.routers.users import _user_fields
    return LoginResponse(**_user_fields(user), **twofa.full_tokens(user))
