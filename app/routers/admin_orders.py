from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.audit import log_admin_action
from app.checkout import expire_stale_orders
from app.dependencies import get_db
from app.models import Order, OrderItem, Payment, Pharmacy, User
from app.schemas import AdminOrderDetailResponse, OrderItemOut
from app.security import require_admin

router = APIRouter(prefix="/admin/orders", tags=["admin-orders"])


class AdminOrderRow(BaseModel):
    id: int
    status: str
    created_at: datetime | None
    pharmacy_id: int
    pharmacy_name: str
    patient_id: int
    patient_name: str
    courier_id: int | None
    prescription_required: bool
    total_kobo: int | None
    payment_status: str | None


class AdminOrderPage(BaseModel):
    items: list[AdminOrderRow]
    next_before_id: int | None


@router.get("", response_model=AdminOrderPage)
def list_admin_orders(
    status: str | None = Query(None, max_length=30),
    pharmacy_id: int | None = Query(None, ge=1),
    patient_id: int | None = Query(None, ge=1),
    limit: int = Query(50, ge=1, le=100),
    before_id: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Paged order list for the admin console. No address, no medicines."""
    query = (
        db.query(Order, Pharmacy, User, Payment)
        .join(Pharmacy, Pharmacy.id == Order.pharmacy_id)
        .join(User, User.id == Order.patient_id)
        .outerjoin(Payment, Payment.order_id == Order.id)
    )
    if status:
        query = query.filter(Order.status == status)
    if pharmacy_id is not None:
        query = query.filter(Order.pharmacy_id == pharmacy_id)
    if patient_id is not None:
        query = query.filter(Order.patient_id == patient_id)
    if before_id is not None:
        query = query.filter(Order.id < before_id)
    rows = query.order_by(Order.id.desc()).limit(limit + 1).all()
    page = rows[:limit]
    return AdminOrderPage(
        items=[
            AdminOrderRow(
                id=o.id, status=o.status, created_at=o.created_at, pharmacy_id=ph.id,
                pharmacy_name=ph.name, patient_id=pt.id, patient_name=pt.full_name,
                courier_id=o.courier_id, prescription_required=o.prescription_required,
                total_kobo=o.total_kobo, payment_status=pay.status if pay is not None else None,
            )
            for o, ph, pt, pay in page
        ],
        next_before_id=page[-1][0].id if len(rows) > limit else None,
    )


@router.get("/{order_id}", response_model=AdminOrderDetailResponse, response_model_exclude_unset=True)
def get_admin_order_detail(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    order = db.query(Order).filter(Order.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")

    patient = db.query(User).filter(User.id == order.patient_id).first()
    pharmacy = db.query(Pharmacy).filter(Pharmacy.id == order.pharmacy_id).first()
    courier = None
    if order.courier_id is not None:
        courier = db.query(User).filter(User.id == order.courier_id).first()

    if patient is None or pharmacy is None:
        raise HTTPException(status_code=404, detail="Order relationship not found")

    payment = db.query(Payment).filter(Payment.order_id == order.id).first()  # one per order (unique)

    # Money and address fields exist only on catalog orders; legacy orders
    # keep their original response shape exactly.
    catalog_fields = {}
    if order.total_kobo is not None:
        catalog_fields = dict(
            delivery_address=order.delivery_address,
            delivery_town=order.delivery_town,
            delivery_town_id=order.delivery_town_id,
            subtotal_kobo=order.subtotal_kobo,
            service_fee_kobo=order.service_fee_kobo,
            delivery_fee_kobo=order.delivery_fee_kobo,
            total_kobo=order.total_kobo,
            commission_kobo=order.commission_kobo,
            pharmacy_payout_kobo=order.pharmacy_payout_kobo,
            courier_payout_kobo=order.courier_payout_kobo,
            items=[OrderItemOut(medicine_id=i.medicine_id, medicine_name=i.medicine_name,
                                unit_price_kobo=i.unit_price_kobo, quantity=i.quantity)
                   for i in db.query(OrderItem).filter(OrderItem.order_id == order.id).order_by(OrderItem.id)],
            paid=payment is not None and payment.status == "successful",
        )

    return AdminOrderDetailResponse(
        id=order.id,
        patient_id=patient.id,
        patient_name=patient.full_name,
        pharmacy_id=pharmacy.id,
        pharmacy_name=pharmacy.name,
        courier_id=courier.id if courier is not None else None,
        courier_name=courier.full_name if courier is not None else None,
        medicine_name=order.medicine_name,
        quantity=order.quantity,
        status=order.status,
        prescription_required=order.prescription_required,
        payment_id=payment.id if payment is not None else None,
        payment_amount_kobo=payment.amount_kobo if payment is not None else None,
        payment_currency=payment.currency if payment is not None else None,
        payment_status=payment.status if payment is not None else None,
        payment_provider=payment.provider if payment is not None else None,
        payment_provider_reference=(
            payment.provider_reference if payment is not None else None
        ),
        **catalog_fields,
    )


@router.post("/expire-stale")
def expire_stale(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Cancel unapproved/unpaid checkout orders past their deadline and
    return their stock. Also runs automatically at every checkout."""
    expired = expire_stale_orders(db)
    log_admin_action(db, current_user, "orders.expire_stale", target_type="order",
                     summary=f"Expired {expired} stale orders", details={"expired": expired},
                     request=request)
    db.commit()
    return {"expired": expired}
