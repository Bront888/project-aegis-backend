import hashlib
from datetime import datetime, timedelta, UTC
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.config import (
    SECRET_KEY,
    ALGORITHM,
    ACCESS_TOKEN_EXPIRE_MINUTES,
    REFRESH_TOKEN_EXPIRE_DAYS,
)
from app import config as app_config
from app.dependencies import get_db
from app.models import User, CourierProfile, PharmacistProfile

pwd_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto"
)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="users/token")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    if expires_delta is None:
        expires_delta = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)

    expire = datetime.now(UTC) + expires_delta
    to_encode.update({"exp": expire, "type": "access"})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def password_version(user: User) -> str:
    """Short fingerprint of the current password hash.

    Embedded in refresh tokens so changing/resetting the password invalidates
    every refresh token issued before it.
    """
    return hashlib.sha256(user.hashed_password.encode()).hexdigest()[:16]


def create_refresh_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = {"sub": data["sub"], "role": data["role"], "pv": data["pv"]}
    if data.get("mfa"):
        to_encode["mfa"] = True
    if expires_delta is None:
        expires_delta = timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)

    expire = datetime.now(UTC) + expires_delta
    to_encode.update({"exp": expire, "type": "refresh"})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def _authenticate(token: str, db: Session, allow_setup: bool) -> User:
    payload = decode_access_token(token)

    # Refresh tokens must never authorize API calls. Tokens issued before
    # the "type" claim existed carry no type and remain valid access tokens.
    if payload.get("type", "access") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    email: str | None = payload.get("sub")
    role: str | None = payload.get("role")

    if email is None or role is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.query(User).filter(User.email == email).first()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if user.role != role or (app_config.PRELAUNCH_MODE and user.role != "admin"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Admin accounts need the second step. This lives here, not in
    # require_admin, because admins also reach shared endpoints (orders,
    # payments...) that only check "signed in".
    if user.role == "admin" and app_config.ADMIN_2FA_REQUIRED:
        has_second_step = payload.get("mfa") is True
        setup_only = allow_setup and payload.get("mfa_setup") is True
        if not (has_second_step or setup_only):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Two-step sign-in required",
            )

    return user


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    return _authenticate(token, db, allow_setup=False)


def get_current_admin_for_2fa(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Admin with a full token OR a setup-only token (2FA endpoints only)."""
    user = _authenticate(token, db, allow_setup=True)
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
    return user


def get_current_active_user(current_user: User = Depends(get_current_user)) -> User:
    return current_user


def get_verified_active_user(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> User:
    """Authenticated user who may touch operational data.

    Pharmacists and couriers may sign in while their application is pending
    or rejected (so they can see their status), but they must not read or act
    on orders and prescriptions until an admin has verified them.
    """
    profile_model = {"pharmacist": PharmacistProfile, "courier": CourierProfile}.get(
        current_user.role
    )
    if profile_model is not None:
        profile = (
            db.query(profile_model)
            .filter(profile_model.user_id == current_user.id)
            .first()
        )
        if profile is None or profile.verification_status != "verified":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Professional verification required",
            )
    return current_user


def require_role(*allowed_roles: str):
    def role_checker(
            current_user: User = Depends(get_current_active_user)
            ):
        if current_user.role not in  allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions"
            )
        return current_user
    return role_checker


def require_role_verified(*allowed_roles: str):
    def checker(current_user: User = Depends(get_verified_active_user)):
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return current_user
    return checker


def require_patient(
        current_user: User = Depends(require_role("patient"))
):
    return current_user


def require_courier(
        current_user: User = Depends(require_role("courier"))
):
    return current_user


def require_verified_courier(
    current_user: User = Depends(require_courier),
    db: Session = Depends(get_db),
):
    profile = (
        db.query(CourierProfile)
        .filter(CourierProfile.user_id == current_user.id)
        .first()
    )

    if profile is None or profile.verification_status != "verified":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Courier account is not verified",
        )

    return current_user


def require_pharmacist(
    current_user: User = Depends(require_role("pharmacist"))
):
    return current_user


def require_verified_pharmacist(
    current_user: User = Depends(require_pharmacist),
    db: Session = Depends(get_db),
):
    profile = (
        db.query(PharmacistProfile)
        .filter(PharmacistProfile.user_id == current_user.id)
        .first()
    )

    if profile is None or profile.verification_status != "verified":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Pharmacist account is not verified",
        )

    if current_user.pharmacy_id is None:
        current_user.pharmacy_id = profile.pharmacy_id

    return current_user


def require_admin(
        current_user: User = Depends(require_role("admin"))
):
    return current_user
