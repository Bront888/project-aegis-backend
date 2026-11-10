"""Delivery code, failed delivery, courier ledger and admin dispatch (#3 sections 5 to 7)."""

import calendar
import hashlib
import hmac
import secrets
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import config
from app.models import CourierEarning, CourierLedgerEntry, Order, User

LAGOS = timezone(timedelta(hours=1))
MAX_CODE_ATTEMPTS = 5
FAILED_REASONS = ("no_answer", "not_home", "refused", "wrong_address")
CODE_VISIBLE_STATUSES = ("processing", "ready_for_delivery", "out_for_delivery")
PAYOUT_DAY = 28


def new_code_salt() -> str:
    return secrets.token_hex(16)


def delivery_code(order: Order) -> str | None:
    if not order.delivery_code_salt:
        return None
    key = hashlib.sha256(f"delivery-code:{config.SECRET_KEY}".encode()).digest()
    mac = hmac.new(key, f"{order.id}:{order.delivery_code_salt}".encode(), hashlib.sha256).hexdigest()
    return f"{int(mac, 16) % 10000:04d}"


def check_code(db: Session, order: Order, submitted: str | None) -> None:
    """Required for catalog orders. Wrong: 400. Five wrong: locked for admin review."""
    expected = delivery_code(order)
    if expected is None:
        return  # legacy order without a code
    if order.delivery_code_locked:
        raise HTTPException(409, "Delivery code locked after too many wrong tries. Contact OSBRONT.")
    if not isinstance(submitted, str) or not hmac.compare_digest(submitted.strip(), expected):
        order.delivery_code_attempts = (order.delivery_code_attempts or 0) + 1
        if order.delivery_code_attempts >= MAX_CODE_ATTEMPTS:
            order.delivery_code_locked = True
        db.commit()
        if order.delivery_code_locked:
            raise HTTPException(409, "Delivery code locked after too many wrong tries. Contact OSBRONT.")
        raise HTTPException(400, "Wrong delivery code")


def _earning_amount(db: Session, order: Order) -> int:
    if order.courier_payout_kobo is not None:
        return order.courier_payout_kobo
    from app.crud import get_active_courier_earning_policy
    return get_active_courier_earning_policy(db).amount_kobo


def record_earning(db: Session, order: Order, courier_id: int, *, failed: bool) -> CourierEarning:
    """One earning per order: full share on delivery, 50% on a failed delivery."""
    existing = db.query(CourierEarning).filter(CourierEarning.order_id == order.id).first()
    if existing is not None:
        return existing
    full = _earning_amount(db, order)
    amount = full // 2 if failed else full
    earning = CourierEarning(courier_id=courier_id, order_id=order.id, amount_kobo=amount,
                             currency="NGN", status="available")
    db.add(earning)
    db.flush()
    db.add(CourierLedgerEntry(
        courier_id=courier_id, earning_id=earning.id, order_id=order.id,
        entry_type="failed_delivery" if failed else "earning", amount_kobo=amount, currency="NGN",
        description=(f"Failed delivery (50%) for order #{order.id}" if failed
                     else f"Delivery earning for order #{order.id}")))
    return earning


def complete(db: Session, order: Order, code: str | None) -> Order:
    if order.status != "out_for_delivery":
        raise HTTPException(409, "Order is not out for delivery")
    if order.courier_id is None:
        raise HTTPException(409, "Order has no courier")
    check_code(db, order, code)
    order.status = "delivered"
    record_earning(db, order, order.courier_id, failed=False)
    return order


def fail(db: Session, order: Order, reason: str, note: str | None) -> Order:
    if order.status != "out_for_delivery":
        raise HTTPException(409, "Order is not out for delivery")
    if order.courier_id is None:
        raise HTTPException(409, "Order has no courier")
    order.status = "delivery_failed"
    order.delivery_failed_reason = reason
    order.delivery_failed_note = (note or "").strip()[:300] or None
    order.delivery_failed_at = datetime.now(timezone.utc)
    record_earning(db, order, order.courier_id, failed=True)
    return order


# ---------- balance and monthly payout ----------

def lagos_today() -> date:
    return datetime.now(LAGOS).date()


def month_bounds_utc(month: str) -> tuple[datetime, datetime]:
    year, mon = int(month[:4]), int(month[5:7])
    start = datetime(year, mon, 1, tzinfo=LAGOS)
    end = datetime(year + (mon == 12), mon % 12 + 1, 1, tzinfo=LAGOS)
    return start.astimezone(timezone.utc).replace(tzinfo=None), end.astimezone(timezone.utc).replace(tzinfo=None)


def next_payout_date(today: date) -> date:
    if today.day <= PAYOUT_DAY:
        return today.replace(day=PAYOUT_DAY)
    year, mon = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
    return date(year, mon, PAYOUT_DAY)


def balance(db: Session, courier_id: int) -> dict:
    total = db.query(func.coalesce(func.sum(CourierLedgerEntry.amount_kobo), 0)).filter(
        CourierLedgerEntry.courier_id == courier_id).scalar()
    today = lagos_today()
    start, end = month_bounds_utc(today.strftime("%Y-%m"))
    month = db.query(func.coalesce(func.sum(CourierLedgerEntry.amount_kobo), 0)).filter(
        CourierLedgerEntry.courier_id == courier_id,
        CourierLedgerEntry.entry_type.in_(("earning", "failed_delivery")),
        CourierLedgerEntry.created_at >= start, CourierLedgerEntry.created_at < end).scalar()
    return {"balance_kobo": int(total), "earned_this_month_kobo": int(month),
            "next_payout_date": next_payout_date(today)}


def month_earnings(db: Session, month: str) -> dict[int, tuple[int, int]]:
    """courier_id -> (amount_kobo, deliveries) earned in that Lagos month."""
    start, end = month_bounds_utc(month)
    rows = (db.query(CourierLedgerEntry.courier_id, func.sum(CourierLedgerEntry.amount_kobo), func.count())
            .filter(CourierLedgerEntry.entry_type.in_(("earning", "failed_delivery")),
                    CourierLedgerEntry.created_at >= start, CourierLedgerEntry.created_at < end)
            .group_by(CourierLedgerEntry.courier_id).all())
    return {cid: (int(amount), int(n)) for cid, amount, n in rows}


def payout_entry(db: Session, courier_id: int, month: str) -> CourierLedgerEntry | None:
    return db.query(CourierLedgerEntry).filter(
        CourierLedgerEntry.courier_id == courier_id, CourierLedgerEntry.entry_type == "payout",
        CourierLedgerEntry.payout_month == month).first()
