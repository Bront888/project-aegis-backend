from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app import crud
from app.models import User
from app.schemas import CourierEarningResponse, CourierEarningsSummary
from app.security import require_verified_courier


router = APIRouter(prefix="/courier/earnings", tags=["courier-finance"])


@router.get("", response_model=CourierEarningsSummary)
def get_courier_earnings(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_courier),
):
    return crud.get_courier_earnings_summary(db, current_user)


@router.get("/history", response_model=list[CourierEarningResponse])
def get_courier_earnings_history(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_courier),
):
    results = crud.get_courier_earnings_history(db, current_user)
    return [
        {
            "id": earning.id,
            "order_id": order.id,
            "medicine_name": order.medicine_name,
            "amount_kobo": earning.amount_kobo,
            "currency": earning.currency,
            "status": earning.status,
            "created_at": earning.created_at,
        }
        for earning, order in results
    ]
