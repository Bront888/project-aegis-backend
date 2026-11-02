from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.checkout import expire_stale_orders
from app.dependencies import get_db
from app.models import Order, Payment, Pharmacy, User
from app.schemas import AdminOrderDetailResponse
from app.security import require_admin

router = APIRouter(prefix="/admin/orders", tags=["admin-orders"])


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

    payment = db.query(Payment).filter(Payment.order_id == order.id).first()

    # Money and address fields exist only on catalog orders; legacy orders
    # keep their original response shape exactly.
    catalog_fields = {}
    if order.total_kobo is not None:
        catalog_fields = dict(
            delivery_address=order.delivery_address,
            subtotal_kobo=order.subtotal_kobo,
            service_fee_kobo=order.service_fee_kobo,
            delivery_fee_kobo=order.delivery_fee_kobo,
            total_kobo=order.total_kobo,
            commission_kobo=order.commission_kobo,
            pharmacy_payout_kobo=order.pharmacy_payout_kobo,
            courier_payout_kobo=order.courier_payout_kobo,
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
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Cancel unapproved/unpaid checkout orders past their deadline and
    return their stock. Also runs automatically at every checkout."""
    return {"expired": expire_stale_orders(db)}
