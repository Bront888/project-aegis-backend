"""Checkout, stock reservation and order expiry for catalog orders.

Security notes
- The client sends only ids and quantities. Prices, fees and totals are
  computed here from the database and config, then frozen on the order.
- Stock is reserved with one conditional UPDATE per line
  (stock_quantity >= qty), so concurrent buyers can never oversell.
- Open unpaid orders per patient are capped so stock cannot be hoarded.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import update
from sqlalchemy.orm import Session

from app import config
from app.models import (
    Medicine,
    Order,
    OrderItem,
    Payment,
    Pharmacy,
    PharmacyInventory,
    Prescription,
    User,
)
from app.coverage import area_for, area_for_id
from app.locations import CHAIN_ERROR
from app.deliveries import new_code_salt
from app.models import PayoutAccount
from app.payouts.service import effective_commission_bps, payout_ready_pharmacy_ids
from datetime import datetime as _dt, timedelta as _td, timezone as _tz
from app.pricing import compute_fees
from app.towns import NOT_COVERED
import logging

log = logging.getLogger("osbront.checkout")

MAX_ORDER_SUBTOTAL_KOBO = 1_000_000_000  # N10,000,000; keeps sums inside int32


class CheckoutError(Exception):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _naive(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=None) if value is not None else None


def _summary_name(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{names[0]} +{len(names) - 1} more"


def create_checkout(db: Session, patient: User, pharmacy_id: int, delivery_address: str, items,
                    delivery_town: str | None = None, delivery_town_id: int | None = None) -> Order:
    expire_stale_orders(db)

    pharmacy = db.query(Pharmacy).filter(Pharmacy.id == pharmacy_id).first()
    if pharmacy is None:
        raise CheckoutError("pharmacy_not_found", "Pharmacy not found")

    if config.REQUIRE_PAYOUT_ACCOUNT and not db.query(
            payout_ready_pharmacy_ids().where(PayoutAccount.pharmacy_id == pharmacy.id).exists()).scalar():
        raise CheckoutError("pharmacy_not_ready", "This pharmacy cannot take orders yet")

    from app.opening import CLOSED, is_open
    if not is_open(pharmacy):
        raise CheckoutError("pharmacy_closed", CLOSED)

    town_display = None
    town_id = None
    if delivery_town_id is not None:
        area = area_for_id(db, pharmacy.id, delivery_town_id)
        if area is None:
            raise CheckoutError("not_covered", NOT_COVERED)
        town_display, town_id = area.display_name, area.town_id
    elif delivery_town is not None:
        if config.REQUIRE_TOWN_IDS:
            raise CheckoutError("bad_location", CHAIN_ERROR)
        area = area_for(db, pharmacy.id, delivery_town)
        if area is None:
            raise CheckoutError("not_covered", NOT_COVERED)
        town_display, town_id = area.display_name, area.town_id
    else:
        if config.REQUIRE_DELIVERY_TOWN:
            raise CheckoutError("not_covered", NOT_COVERED)
        log.info("checkout.delivery_town_missing")  # rollout metric; no user data

    if len(items) > config.MAX_CART_LINES:
        raise CheckoutError("bad_cart", f"At most {config.MAX_CART_LINES} different medicines per order")
    if any(i.quantity > config.MAX_LINE_QUANTITY for i in items):
        raise CheckoutError("bad_cart", f"At most {config.MAX_LINE_QUANTITY} of one medicine per order")

    open_unpaid = (
        db.query(Order)
        .outerjoin(Payment, Payment.order_id == Order.id)
        .filter(
            Order.patient_id == patient.id,
            Order.total_kobo.isnot(None),
            Order.status == "pending",
            (Payment.id.is_(None)) | (Payment.status != "successful"),
        )
        .count()
    )
    if open_unpaid >= config.MAX_OPEN_UNPAID_ORDERS:
        raise CheckoutError(
            "too_many_open_orders",
            "You have too many unpaid orders. Pay for or cancel one first.",
        )

    wanted = sorted(items, key=lambda i: i.medicine_id)
    lines = []
    for item in wanted:
        row = (
            db.query(PharmacyInventory, Medicine)
            .join(Medicine, Medicine.id == PharmacyInventory.medicine_id)
            .filter(
                PharmacyInventory.pharmacy_id == pharmacy.id,
                PharmacyInventory.medicine_id == item.medicine_id,
                PharmacyInventory.is_available.is_(True),
                Medicine.is_active.is_(True),
            )
            .first()
        )
        if row is None:
            raise CheckoutError("item_not_sold", "An item in your cart is not sold by this pharmacy")
        inv, medicine = row
        if inv.stock_quantity < item.quantity:
            raise CheckoutError("insufficient_stock", f"Not enough stock for {medicine.name}")
        lines.append((inv, medicine, item.quantity))

    subtotal = sum(inv.price_kobo * qty for inv, _, qty in lines)
    if subtotal > MAX_ORDER_SUBTOTAL_KOBO:
        raise CheckoutError("bad_cart", "Order value is too large")
    if subtotal < config.MIN_ORDER_SUBTOTAL_KOBO:
        raise CheckoutError(
            "below_minimum",
            f"Minimum order is {config.MIN_ORDER_SUBTOTAL_KOBO / 100:,.2f} naira before fees",
        )

    # Reserve stock atomically; any shortfall aborts the whole checkout.
    for inv, medicine, qty in lines:
        result = db.execute(
            update(PharmacyInventory)
            .where(
                PharmacyInventory.id == inv.id,
                PharmacyInventory.stock_quantity >= qty,
            )
            .values(stock_quantity=PharmacyInventory.stock_quantity - qty)
        )
        if result.rowcount != 1:
            db.rollback()
            raise CheckoutError("insufficient_stock", f"Not enough stock for {medicine.name}")

    # Frozen on the order: the pharmacy's rate today (launch rate if still running).
    bps = effective_commission_bps(pharmacy, _dt.now(_tz(_td(hours=1))).date())
    fees = compute_fees(subtotal, bps)
    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name=_summary_name([m.name for _, m, _ in lines]),
        quantity=sum(q for _, _, q in lines),
        prescription_required=any(m.requires_prescription for _, m, _ in lines),
        status="pending",
        delivery_address=delivery_address,
        delivery_town=town_display,
        delivery_town_id=town_id,
        subtotal_kobo=fees.subtotal_kobo,
        service_fee_kobo=fees.service_fee_kobo,
        delivery_fee_kobo=fees.delivery_fee_kobo,
        total_kobo=fees.total_kobo,
        commission_bps=bps,
        commission_kobo=fees.commission_kobo,
        pharmacy_payout_kobo=fees.pharmacy_payout_kobo,
        courier_payout_kobo=fees.courier_payout_kobo,
        stock_reserved=True,
        delivery_code_salt=new_code_salt(),
    )
    db.add(order)
    db.flush()
    for inv, medicine, qty in lines:
        db.add(
            OrderItem(
                order_id=order.id,
                medicine_id=medicine.id,
                medicine_name=medicine.name,
                requires_prescription=medicine.requires_prescription,
                unit_price_kobo=inv.price_kobo,
                quantity=qty,
            )
        )
    db.commit()
    db.refresh(order)
    return order


def release_stock(db: Session, order: Order) -> None:
    """Return reserved stock. Idempotent; the caller commits."""
    if not order.stock_reserved:
        return
    items = db.query(OrderItem).filter(OrderItem.order_id == order.id).all()
    for item in items:
        db.execute(
            update(PharmacyInventory)
            .where(
                PharmacyInventory.pharmacy_id == order.pharmacy_id,
                PharmacyInventory.medicine_id == item.medicine_id,
            )
            .values(stock_quantity=PharmacyInventory.stock_quantity + item.quantity)
        )
    order.stock_reserved = False


def has_successful_payment(db: Session, order_id: int) -> bool:
    return (
        db.query(Payment.id)
        .filter(Payment.order_id == order_id, Payment.status == "successful")
        .first()
        is not None
    )


def reject_and_release(db: Session, order: Order, note: str | None = None) -> None:
    """Move a pending order to the terminal 'rejected' state and free stock."""
    order.status = "rejected"
    if note:
        order.internal_notes = note
    release_stock(db, order)


# A payment that was just sent to Paystack may still succeed; give it time
# before expiring the order underneath it.
PAYMENT_IN_FLIGHT_GRACE = timedelta(minutes=30)


def expire_stale_orders(db: Session, now: datetime | None = None) -> int:
    now = _naive(now) or _utcnow()
    candidates = (
        db.query(Order)
        .filter(
            Order.total_kobo.isnot(None),
            Order.status == "pending",
            Order.stock_reserved.is_(True),
        )
        .all()
    )
    expired = 0
    for order in candidates:
        payment = db.query(Payment).filter(Payment.order_id == order.id).first()
        if payment is not None:
            if payment.status == "successful":
                continue
            if (
                payment.provider_reference
                and payment.status in {"pending", "processing"}
                and _naive(payment.updated_at) + PAYMENT_IN_FLIGHT_GRACE > now
            ):
                continue

        start = _naive(order.created_at)
        window = config.ORDER_PAYMENT_EXPIRY_MINUTES
        if order.prescription_required:
            rx = db.query(Prescription).filter(Prescription.order_id == order.id).first()
            if rx is not None and rx.status == "approved" and rx.reviewed_at is not None:
                start = _naive(rx.reviewed_at)
            else:
                window = config.ORDER_APPROVAL_EXPIRY_MINUTES
        if start is not None and now > start + timedelta(minutes=window):
            reject_and_release(db, order, "Expired: not approved or paid in time")
            expired += 1
    if expired:
        db.commit()
    return expired
