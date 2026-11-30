"""Who may see what on an order.

Orders are serialised through here so the privacy rules live in one place:
- delivery address: the patient, the assigned courier, admins. Never a
  pharmacist, never a courier who has not accepted the job.
- patient phone (30 Nov): the assigned courier only, and only while the
  delivery is in progress (ready_for_delivery after accepting, or
  out_for_delivery), so the rider can call before reporting a failed
  delivery. Gone once the order is delivered or failed.
- itemised medicines: patient, the order's pharmacy, admins. Never couriers
  (a rider does not need to know what the patient is taking).
- patient totals: patient and admins. Pharmacist sees the subtotal and its
  own payout. Commission is admin-only.
"""

from app.deliveries import CODE_VISIBLE_STATUSES, delivery_code

from sqlalchemy.orm import Session

from app.models import Order, OrderItem, Payment, Prescription, User
from app.schemas import OrderItemOut, OrderResponse

COURIER_MASKED_NAME = "Medicine order"


COURIER_CALL_STATUSES = frozenset({"ready_for_delivery", "out_for_delivery"})


def is_catalog_order(order: Order) -> bool:
    return order.total_kobo is not None


def _review_state(order: Order, prescription: Prescription | None) -> str:
    if not order.prescription_required:
        return "not_required"
    if prescription is None or prescription.status == "pending_review":
        return "pending"
    return "approved" if prescription.status == "approved" else "rejected"


def payment_allowed(order: Order, prescription: Prescription | None) -> bool:
    if order.status != "pending":
        return False
    return _review_state(order, prescription) in {"not_required", "approved"}


def serialize_orders(db: Session, orders: list[Order], viewer: User) -> list[OrderResponse]:
    ids = [o.id for o in orders if is_catalog_order(o)]
    items_by_order: dict[int, list[OrderItem]] = {}
    rx_by_order: dict[int, Prescription] = {}
    paid: set[int] = set()
    if ids:
        paid = {pid for (pid,) in db.query(Payment.order_id)
                .filter(Payment.order_id.in_(ids), Payment.status == "successful")}
        for item in db.query(OrderItem).filter(OrderItem.order_id.in_(ids)).order_by(OrderItem.id):
            items_by_order.setdefault(item.order_id, []).append(item)
        for rx in db.query(Prescription).filter(Prescription.order_id.in_(ids)):
            rx_by_order[rx.order_id] = rx
    phones: dict[int, str] = {}
    if viewer.role == "courier":
        active = [o for o in orders if o.courier_id == viewer.id and o.status in COURIER_CALL_STATUSES]
        if active:
            phones = {uid: phone for uid, phone in db.query(User.id, User.phone_number)
                      .filter(User.id.in_({o.patient_id for o in active}))}
    out = [_one(o, viewer, items_by_order.get(o.id, []), rx_by_order.get(o.id), o.id in paid) for o in orders]
    for o, resp in zip(orders, out):
        if (viewer.role == "courier" and is_catalog_order(o) and o.courier_id == viewer.id
                and o.status in COURIER_CALL_STATUSES):
            resp.patient_phone = phones.get(o.patient_id)
    return out


def serialize_order(db: Session, order: Order, viewer: User) -> OrderResponse:
    return serialize_orders(db, [order], viewer)[0]


def _one(order: Order, viewer: User, items: list[OrderItem], rx: Prescription | None,
         is_paid: bool = False) -> OrderResponse:
    # Build from the legacy fields only. Validating the ORM object directly
    # would copy every matching column (commission, payout, address...) and
    # leak it to whoever is asking; everything else is opted in below.
    out = OrderResponse(
        id=order.id,
        medicine_name=order.medicine_name,
        quantity=order.quantity,
        status=order.status,
        prescription_required=order.prescription_required,
        created_at=order.created_at,
        updated_at=order.updated_at,
    )
    if not is_catalog_order(order):
        return out

    role = viewer.role
    is_owner = role == "patient" and order.patient_id == viewer.id
    is_admin = role == "admin"
    is_pharmacy = role == "pharmacist" and order.pharmacy_id == viewer.pharmacy_id
    is_assigned_courier = role == "courier" and order.courier_id == viewer.id

    if is_owner or is_admin or is_assigned_courier:
        out.delivery_address = order.delivery_address
    if is_owner or is_admin or is_assigned_courier or is_pharmacy:
        out.delivery_town = order.delivery_town  # town only; never the street address
        out.delivery_town_id = order.delivery_town_id
    if is_owner and order.status in CODE_VISIBLE_STATUSES:
        out.delivery_code = delivery_code(order)  # never to couriers, pharmacists or admins
    if order.status == "delivery_failed" and (is_owner or is_admin or is_assigned_courier or is_pharmacy):
        out.delivery_failed_reason = order.delivery_failed_reason
    if is_owner or is_admin or is_pharmacy:
        out.items = [
            OrderItemOut(
                medicine_id=i.medicine_id,
                medicine_name=i.medicine_name,
                unit_price_kobo=i.unit_price_kobo,
                quantity=i.quantity,
            )
            for i in items
        ]
        out.prescription_review = _review_state(order, rx)
        out.payment_allowed = payment_allowed(order, rx)
        out.paid = is_paid
        out.subtotal_kobo = order.subtotal_kobo
    else:
        out.medicine_name = COURIER_MASKED_NAME
    if is_owner or is_admin:
        out.service_fee_kobo = order.service_fee_kobo
        out.delivery_fee_kobo = order.delivery_fee_kobo
        out.total_kobo = order.total_kobo
    if is_pharmacy or is_admin:
        out.pharmacy_payout_kobo = order.pharmacy_payout_kobo
    if is_admin:
        out.commission_kobo = order.commission_kobo
    return out
