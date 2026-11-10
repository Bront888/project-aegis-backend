"""Admin dispatch for riders on ordinary phones (#3 section 7) and the monthly
courier payout (#3 section 5). Every write is audited.

The admin never sees the delivery code: the rider reads it from the patient
and the admin types it in.
"""

import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import deliveries
from app.audit import log_admin_action
from app.dependencies import get_db
from app.locations import location_of
from app.models import CourierLedgerEntry, CourierProfile, Order, User
from app.order_state import is_valid_transition
from app.payouts import service as payouts
from app.security import require_admin

router = APIRouter(prefix="/admin", tags=["Admin Dispatch"])
MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
ACTIVE_STATUSES = ("ready_for_delivery", "out_for_delivery")


class AssignIn(BaseModel):
    courier_id: int = Field(ge=1)


class CodeIn(BaseModel):
    delivery_code: str = Field(min_length=1, max_length=10)


class FailIn(BaseModel):
    reason: str = Field(pattern="^(no_answer|not_home|refused|wrong_address)$")
    note: str | None = Field(None, max_length=300)


class PaidIn(BaseModel):
    month: str
    transfer_reference: str = Field(min_length=3, max_length=100)


def _order(db: Session, order_id: int) -> Order:
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(404, "Order not found")
    return order


def _view(order: Order) -> dict:
    return {"id": order.id, "status": order.status, "courier_id": order.courier_id,
            "delivery_town": order.delivery_town, "delivery_code_locked": bool(order.delivery_code_locked),
            "delivery_failed_reason": order.delivery_failed_reason}


def _verified_courier(db: Session, courier_id: int) -> User:
    user = db.get(User, courier_id)
    profile = db.query(CourierProfile).filter(CourierProfile.user_id == courier_id).first()
    if user is None or user.role != "courier" or profile is None or profile.verification_status != "verified":
        raise HTTPException(422, "Choose a verified courier")
    return user


@router.get("/couriers")
def list_couriers(town_id: int | None = Query(None, ge=1), db: Session = Depends(get_db),
                  _: User = Depends(require_admin)):
    """Verified couriers for dispatch, with phone and riding town."""
    q = (db.query(User).join(CourierProfile, CourierProfile.user_id == User.id)
         .filter(User.role == "courier", CourierProfile.verification_status == "verified"))
    if town_id is not None:
        q = q.filter(User.town_id == town_id)
    active = dict(db.query(Order.courier_id, func.count()).filter(Order.status.in_(ACTIVE_STATUSES))
                  .group_by(Order.courier_id).all())
    return [{"id": u.id, "name": u.full_name, "phone_number": u.phone_number,
             "location": location_of(db, u), "active_deliveries": int(active.get(u.id, 0))}
            for u in q.order_by(User.full_name).all()]


@router.get("/dispatch")
def dispatch_queue(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """Orders waiting for a rider or on the road, oldest first."""
    rows = (db.query(Order).filter(Order.status.in_(ACTIVE_STATUSES))
            .order_by(Order.created_at, Order.id).limit(200).all())
    return [{**_view(o), "pharmacy_id": o.pharmacy_id, "created_at": o.created_at,
             "delivery_address": o.delivery_address} for o in rows]


@router.post("/orders/{order_id}/assign-courier")
def assign_courier(order_id: int, payload: AssignIn, request: Request, db: Session = Depends(get_db),
                   admin: User = Depends(require_admin)):
    order = _order(db, order_id)
    if order.status != "ready_for_delivery":
        raise HTTPException(409, "Order is not ready for delivery")
    courier = _verified_courier(db, payload.courier_id)
    previous = order.courier_id
    order.courier_id = courier.id
    log_admin_action(db, admin, "order.dispatch", target_type="order", target_id=order.id,
                     summary=f"Assigned courier #{courier.id}",
                     details={"old_courier_id": previous, "new_courier_id": courier.id}, request=request)
    db.commit()
    return _view(order)


@router.post("/orders/{order_id}/start-delivery")
def start_delivery(order_id: int, request: Request, db: Session = Depends(get_db),
                   admin: User = Depends(require_admin)):
    order = _order(db, order_id)
    if order.status != "ready_for_delivery" or order.courier_id is None:
        raise HTTPException(409, "Assign a courier to an order that is ready first")
    if not is_valid_transition(order.status, "out_for_delivery"):
        raise HTTPException(409, "Invalid order status transition")
    order.status = "out_for_delivery"
    log_admin_action(db, admin, "order.start_delivery", target_type="order", target_id=order.id,
                     summary="Delivery started on the rider's behalf",
                     details={"courier_id": order.courier_id}, request=request)
    db.commit()
    return _view(order)


@router.post("/orders/{order_id}/complete-delivery")
def complete_delivery(order_id: int, payload: CodeIn, request: Request, db: Session = Depends(get_db),
                      admin: User = Depends(require_admin)):
    order = _order(db, order_id)
    try:
        deliveries.complete(db, order, payload.delivery_code)
    except HTTPException as exc:
        if exc.status_code in (400, 409) and order.delivery_code_attempts:
            log_admin_action(db, admin, "order.complete_delivery.failed_code", target_type="order",
                             target_id=order.id, summary="Wrong delivery code entered",
                             details={"attempts": order.delivery_code_attempts}, request=request)
            db.commit()
        raise
    log_admin_action(db, admin, "order.complete_delivery", target_type="order", target_id=order.id,
                     summary="Delivery completed on the rider's behalf",
                     details={"courier_id": order.courier_id}, request=request)
    db.commit()
    return _view(order)


@router.post("/orders/{order_id}/delivery-failed")
def delivery_failed(order_id: int, payload: FailIn, request: Request, db: Session = Depends(get_db),
                    admin: User = Depends(require_admin)):
    order = _order(db, order_id)
    deliveries.fail(db, order, payload.reason, payload.note)
    log_admin_action(db, admin, "order.delivery_failed", target_type="order", target_id=order.id,
                     summary="Failed delivery recorded", details={"reason": payload.reason,
                                                                  "courier_id": order.courier_id},
                     request=request)
    db.commit()
    return _view(order)


@router.post("/orders/{order_id}/unlock-delivery-code")
def unlock_code(order_id: int, request: Request, db: Session = Depends(get_db),
                admin: User = Depends(require_admin)):
    order = _order(db, order_id)
    before = order.delivery_code_attempts
    order.delivery_code_locked = False
    order.delivery_code_attempts = 0
    log_admin_action(db, admin, "order.delivery_code_unlock", target_type="order", target_id=order.id,
                     summary="Delivery code unlocked after review", details={"attempts_before": before},
                     request=request)
    db.commit()
    return _view(order)


# ---------- monthly courier payout (the 28th) ----------

@router.get("/payouts/couriers")
def courier_payouts(month: str = Query(...), db: Session = Depends(get_db), _: User = Depends(require_admin)):
    if not MONTH.match(month):
        raise HTTPException(422, "month must be YYYY-MM")
    out = []
    for courier_id, (amount, n) in sorted(deliveries.month_earnings(db, month).items()):
        user = db.get(User, courier_id)
        account = payouts.current(db, "courier", courier_id, "active")
        paid = deliveries.payout_entry(db, courier_id, month)
        out.append({"courier_id": courier_id, "name": user.full_name if user else None,
                    "bank_name": account.bank_name if account else None,
                    "account_name": account.account_name if account else None,
                    "account_last4": account.account_last4 if account else None,
                    "amount_kobo": amount, "deliveries": n, "paid": paid is not None,
                    "transfer_reference": paid.transfer_reference if paid else None})
    return out


@router.post("/payouts/couriers/{courier_id}/paid")
def mark_paid(courier_id: int, payload: PaidIn, request: Request, db: Session = Depends(get_db),
              admin: User = Depends(require_admin)):
    if not MONTH.match(payload.month):
        raise HTTPException(422, "month must be YYYY-MM")
    existing = deliveries.payout_entry(db, courier_id, payload.month)
    if existing is not None:  # idempotent per courier and month
        return {"courier_id": courier_id, "month": payload.month, "amount_kobo": -existing.amount_kobo,
                "transfer_reference": existing.transfer_reference, "already_recorded": True}
    amount, _n = deliveries.month_earnings(db, payload.month).get(courier_id, (0, 0))
    if amount <= 0:
        raise HTTPException(409, "Nothing earned in that month")
    entry = CourierLedgerEntry(courier_id=courier_id, entry_type="payout", amount_kobo=-amount, currency="NGN",
                               description=f"Monthly payout {payload.month}", payout_month=payload.month,
                               transfer_reference=payload.transfer_reference.strip(), recorded_by=admin.id)
    db.add(entry)
    log_admin_action(db, admin, "courier_payout.paid", target_type="courier", target_id=courier_id,
                     summary=f"Marked {payload.month} paid", details={"month": payload.month, "amount_kobo": amount},
                     request=request)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = deliveries.payout_entry(db, courier_id, payload.month)
        return {"courier_id": courier_id, "month": payload.month, "amount_kobo": -existing.amount_kobo,
                "transfer_reference": existing.transfer_reference, "already_recorded": True}
    return {"courier_id": courier_id, "month": payload.month, "amount_kobo": amount,
            "transfer_reference": entry.transfer_reference, "already_recorded": False}
