from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.models import User
from app.schemas import RefreshRequest, RefreshResponse
from app.security import (
    create_access_token,
    create_refresh_token,
    decode_access_token,
)

router = APIRouter(prefix="/auth", tags=["Auth"])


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

    data = {"sub": user.email, "role": user.role}
    return RefreshResponse(
        access_token=create_access_token(data=data),
        refresh_token=create_refresh_token(data=data),
    )
