"""Courier balance (#3 section 5). Paid by hand on the 28th."""

from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import deliveries
from app.dependencies import get_db
from app.models import User
from app.security import require_verified_courier

router = APIRouter(prefix="/courier", tags=["courier-finance"])


class Balance(BaseModel):
    balance_kobo: int
    earned_this_month_kobo: int
    next_payout_date: date


@router.get("/balance", response_model=Balance)
def get_balance(db: Session = Depends(get_db), user: User = Depends(require_verified_courier)):
    return deliveries.balance(db, user.id)
