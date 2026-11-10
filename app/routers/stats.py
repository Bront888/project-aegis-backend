"""Read-only dashboard statistics for verified pharmacists and couriers.

Aggregation is done in Python over a bounded date range so that day
bucketing (Lagos time) behaves identically on SQLite and PostgreSQL. This is
fine at launch volumes; move to SQL group-by if a pharmacy exceeds ~10k
orders in 90 days.
"""

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import config
from app.dependencies import get_db
from app.models import (
    CourierEarning,
    Order,
    PharmacistProfile,
    Payment,
    Prescription,
    User,
)
from app.security import require_verified_courier, require_verified_pharmacist

router = APIRouter(tags=["Stats"])

ORDER_STATUSES = [
    "pending",
    "processing",
    "ready_for_delivery",
    "out_for_delivery",
    "delivered",
    "rejected",
    "delivery_failed",
]


def _offset() -> timedelta:
    return timedelta(hours=config.STATS_UTC_OFFSET_HOURS)


def _local_day(value: datetime) -> date:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return (value + _offset()).date()


def _window(days: int) -> tuple[list[date], datetime]:
    """Local dates (oldest first) and the UTC start of the window (naive)."""
    today = _local_day(datetime.now(timezone.utc))
    dates = [today - timedelta(days=n) for n in range(days - 1, -1, -1)]
    start_utc = datetime.combine(dates[0], datetime.min.time()) - _offset()
    return dates, start_utc


# ---------------------------------------------------------------- schemas
class StatusCount(BaseModel):
    status: str
    count: int


class DayOrders(BaseModel):
    date: date
    orders: int
    delivered: int


class DayAmount(BaseModel):
    date: date
    amount_kobo: int


class TopMedicine(BaseModel):
    medicine_name: str
    orders: int
    quantity: int


class PharmacistQueue(BaseModel):
    pending: int
    processing: int
    ready_for_delivery: int
    prescriptions_awaiting_review: int


class PharmacistStats(BaseModel):
    range_days: int
    generated_at: datetime
    currency: str = "NGN"
    total_orders: int
    prescription_orders: int
    revenue_kobo: int
    queue: PharmacistQueue
    status_breakdown: list[StatusCount]
    orders_per_day: list[DayOrders]
    revenue_per_day: list[DayAmount]
    top_medicines: list[TopMedicine]


class DayDeliveries(BaseModel):
    date: date
    deliveries: int
    earnings_kobo: int


class CourierStats(BaseModel):
    range_days: int
    generated_at: datetime
    currency: str = "NGN"
    deliveries: int
    earnings_kobo: int
    average_earning_kobo: int
    active_deliveries: int
    available_jobs: int
    deliveries_per_day: list[DayDeliveries]


# -------------------------------------------------------------- endpoints
@router.get("/pharmacist/stats", response_model=PharmacistStats)
def pharmacist_stats(
    days: int = Query(7, ge=1, le=90),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_pharmacist),
):
    profile = (
        db.query(PharmacistProfile)
        .filter(PharmacistProfile.user_id == current_user.id)
        .one()
    )
    pharmacy_id = profile.pharmacy_id
    dates, start = _window(days)

    orders = (
        db.query(
            Order.status,
            Order.created_at,
            Order.updated_at,
            Order.medicine_name,
            Order.quantity,
            Order.prescription_required,
        )
        .filter(Order.pharmacy_id == pharmacy_id, Order.created_at >= start)
        .all()
    )

    by_status = Counter(row.status for row in orders)
    created = Counter(_local_day(row.created_at) for row in orders)
    delivered = Counter(
        _local_day(row.updated_at or row.created_at)
        for row in orders
        if row.status == "delivered"
    )

    medicines: dict[str, dict] = defaultdict(lambda: {"orders": 0, "quantity": 0, "name": ""})
    for row in orders:
        entry = medicines[row.medicine_name.strip().lower()]
        entry["name"] = entry["name"] or row.medicine_name.strip()
        entry["orders"] += 1
        entry["quantity"] += row.quantity
    top = sorted(medicines.values(), key=lambda m: (-m["orders"], -m["quantity"], m["name"]))[:5]

    payments = (
        db.query(Payment.amount_kobo, Payment.updated_at)
        .join(Order, Order.id == Payment.order_id)
        .filter(
            Order.pharmacy_id == pharmacy_id,
            Payment.status == "successful",
            Payment.updated_at >= start,
        )
        .all()
    )
    revenue_by_day: Counter = Counter()
    for amount, paid_at in payments:
        revenue_by_day[_local_day(paid_at)] += amount

    # The queue is live work, so it ignores the chart window.
    queue_counts = dict(
        db.query(Order.status, func.count(Order.id))
        .filter(Order.pharmacy_id == pharmacy_id, Order.status.in_(["pending", "processing", "ready_for_delivery"]))
        .group_by(Order.status)
        .all()
    )
    awaiting_rx = (
        db.query(Prescription)
        .join(Order, Order.id == Prescription.order_id)
        .filter(Order.pharmacy_id == pharmacy_id, Prescription.status == "pending_review")
        .count()
    )

    return PharmacistStats(
        range_days=days,
        generated_at=datetime.now(timezone.utc),
        total_orders=len(orders),
        prescription_orders=sum(1 for row in orders if row.prescription_required),
        revenue_kobo=sum(revenue_by_day.values()),
        queue=PharmacistQueue(
            pending=queue_counts.get("pending", 0),
            processing=queue_counts.get("processing", 0),
            ready_for_delivery=queue_counts.get("ready_for_delivery", 0),
            prescriptions_awaiting_review=awaiting_rx,
        ),
        status_breakdown=[StatusCount(status=s, count=by_status.get(s, 0)) for s in ORDER_STATUSES],
        orders_per_day=[DayOrders(date=d, orders=created.get(d, 0), delivered=delivered.get(d, 0)) for d in dates],
        revenue_per_day=[DayAmount(date=d, amount_kobo=revenue_by_day.get(d, 0)) for d in dates],
        top_medicines=[
            TopMedicine(medicine_name=m["name"], orders=m["orders"], quantity=m["quantity"])
            for m in top
        ],
    )


@router.get("/courier/stats", response_model=CourierStats)
def courier_stats(
    days: int = Query(7, ge=1, le=90),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_courier),
):
    dates, start = _window(days)

    earnings = (
        db.query(CourierEarning.amount_kobo, CourierEarning.created_at)
        .filter(CourierEarning.courier_id == current_user.id, CourierEarning.created_at >= start)
        .all()
    )
    count_by_day: Counter = Counter()
    amount_by_day: Counter = Counter()
    for amount, created_at in earnings:
        day = _local_day(created_at)
        count_by_day[day] += 1
        amount_by_day[day] += amount

    total_amount = sum(amount_by_day.values())
    total_deliveries = len(earnings)

    active = (
        db.query(Order)
        .filter(Order.courier_id == current_user.id, Order.status == "out_for_delivery")
        .count()
    )
    available = (
        db.query(Order)
        .filter(Order.status == "ready_for_delivery", Order.courier_id.is_(None))
        .count()
    )

    return CourierStats(
        range_days=days,
        generated_at=datetime.now(timezone.utc),
        deliveries=total_deliveries,
        earnings_kobo=total_amount,
        average_earning_kobo=total_amount // total_deliveries if total_deliveries else 0,
        active_deliveries=active,
        available_jobs=available,
        deliveries_per_day=[
            DayDeliveries(date=d, deliveries=count_by_day.get(d, 0), earnings_kobo=amount_by_day.get(d, 0))
            for d in dates
        ],
    )
