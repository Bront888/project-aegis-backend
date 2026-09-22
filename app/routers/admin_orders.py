from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.models import Order, Pharmacy, User
from app.schemas import AdminOrderDetailResponse
from app.security import require_admin

router = APIRouter(prefix="/admin/orders", tags=["admin-orders"])


@router.get("/{order_id}", response_model=AdminOrderDetailResponse)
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
    )
