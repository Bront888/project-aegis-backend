import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app import password_reset
from app.dependencies import get_db
from app.models import User
from app.schemas import (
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
    if user is None or user.role != claims.get("role"):
        raise _unauthorized()
    # A password change/reset invalidates all earlier refresh tokens.
    if claims.get("pv") != password_version(user):
        raise _unauthorized()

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
