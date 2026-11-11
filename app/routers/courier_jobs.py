"""Rider job board (verified couriers).

Open jobs show the pickup pharmacy, the delivery TOWN and what the rider
earns. Never the patient, the street address or medicine names: the address
appears only after the rider accepts (GET /orders/{id}).
"""

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.deliveries import _earning_amount
from app.dependencies import get_db
from app.models import Order, Pharmacy, User
from app.security import require_verified_courier

router = APIRouter(prefix="/courier", tags=["Courier Jobs"])


class Pickup(BaseModel):
    pharmacy_id: int
    name: str
    street_address: str | None
    town: str | None


class Job(BaseModel):
    order_id: int
    status: str
    pickup: Pickup
    delivery_town: str | None
    delivery_town_id: int | None
    earning_kobo: int
    created_at: datetime | None


def _job(db: Session, order: Order) -> dict:
    pharmacy = db.get(Pharmacy, order.pharmacy_id)
    return {
        "order_id": order.id, "status": order.status,
        "pickup": {"pharmacy_id": pharmacy.id, "name": pharmacy.name,
                   "street_address": pharmacy.street_address, "town": pharmacy.city},
        "delivery_town": order.delivery_town, "delivery_town_id": order.delivery_town_id,
        "earning_kobo": _earning_amount(db, order), "created_at": order.created_at,
    }


@router.get("/jobs", response_model=list[Job])
def open_jobs(town_id: int | None = Query(None, ge=1), db: Session = Depends(get_db),
              user: User = Depends(require_verified_courier)):
    """Ready orders with no rider yet, oldest first. Optional town filter."""
    q = db.query(Order).filter(Order.status == "ready_for_delivery", Order.courier_id.is_(None))
    if town_id is not None:
        q = q.filter(Order.delivery_town_id == town_id)
    return [_job(db, o) for o in q.order_by(Order.created_at, Order.id).limit(100).all()]


@router.get("/deliveries", response_model=list[Job])
def my_active_deliveries(db: Session = Depends(get_db), user: User = Depends(require_verified_courier)):
    """The rider's accepted jobs that are not finished. Open each with GET /orders/{id} for the address."""
    rows = (db.query(Order).filter(Order.courier_id == user.id,
                                   Order.status.in_(("ready_for_delivery", "out_for_delivery")))
            .order_by(Order.created_at, Order.id).all())
    return [_job(db, o) for o in rows]
