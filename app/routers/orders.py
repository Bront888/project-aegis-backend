from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from app.dependencies import get_db
from app.schemas import (
    CheckoutRequest,
    MedicineOrder,
    OrderResponse,
    OrderTransition,
    MessageResponse,
)
from app import crud
from app.checkout import CheckoutError, create_checkout
from app.order_view import serialize_order, serialize_orders
from app.security import get_verified_active_user, require_patient as require_verified_patient, require_verified_pharmacist, require_verified_courier
from app.models import Order, User
from app import deliveries
from pydantic import BaseModel, Field

router = APIRouter(prefix="/orders", tags=["orders"])

@router.post("", response_model=OrderResponse, status_code=201)
def create_order(
    order: MedicineOrder,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_verified_active_user),
):
    created_order = crud.create_order(db=db, order=order, current_user=current_user)

    if created_order is None:
        raise HTTPException(status_code=404, detail="Pharmacy not found")
    
    return serialize_order(db, created_order, current_user)


_CHECKOUT_STATUS = {
    "pharmacy_not_found": 404,
    "item_not_sold": 400,
    "insufficient_stock": 409,
    "bad_cart": 422,
    "below_minimum": 422,
    "too_many_open_orders": 429,
    "not_covered": 422,
    "bad_location": 422,
    "pharmacy_not_ready": 409,
    "pharmacy_closed": 409,
}


@router.post("/checkout", response_model=OrderResponse, status_code=201)
def checkout(
    payload: CheckoutRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_patient),
):
    try:
        order = create_checkout(
            db,
            current_user,
            payload.pharmacy_id,
            payload.delivery_address,
            payload.items,
            delivery_town=payload.delivery_town,
            delivery_town_id=payload.delivery_town_id,
        )
    except CheckoutError as exc:
        raise HTTPException(status_code=_CHECKOUT_STATUS.get(exc.code, 400), detail=exc.detail)
    return serialize_order(db, order, current_user)


@router.get("", response_model=list[OrderResponse])
def get_orders(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_verified_active_user),
):
    return serialize_orders(db, crud.get_orders(db, current_user), current_user)


@router.get("/history", response_model=list[OrderResponse])
def get_courier_delivery_history(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_courier),
):
    return serialize_orders(db, crud.get_courier_delivery_history(db, current_user), current_user)


@router.get("/{order_id}", response_model=OrderResponse)
def get_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_verified_active_user),
):
    order = crud.get_order(db, order_id, current_user)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return serialize_order(db, order, current_user)


@router.put("/{order_id}", response_model=OrderResponse)
def update_order(
    order_id: int,
    order: MedicineOrder,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_verified_active_user),
):
    order_to_update = crud.update_order(db, order_id, order, current_user)

    if order_to_update is None:
        raise HTTPException(status_code=404, detail="Order not found")

    if order_to_update == "order_locked":
        raise HTTPException(
            status_code=409,
            detail="Order cannot be updated after processing has started",
        )

    return serialize_order(db, order_to_update, current_user)


@router.delete("/{order_id}", response_model=MessageResponse)
def delete_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_verified_active_user),
):
    order_to_delete = crud.delete_order(db, order_id, current_user)
    if order_to_delete is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if order_to_delete == "order_locked":
        raise HTTPException(
            status_code=409,
            detail="Checkout orders cannot be deleted; cancel the order instead",
        )
    return MessageResponse(message="Order deleted successfully")


@router.post("/{order_id}/transition", response_model=OrderResponse)
def transition_order(
    order_id: int,
    transition: OrderTransition,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_verified_active_user),
):
    result = crud.transition_order(
        db,
        order_id,
        transition.status,
        current_user,
    )

    if result is None:
        raise HTTPException(status_code=404, detail="Order not found")

    if result == "prescription_required":
        raise HTTPException(
            status_code=409,
            detail="Approved prescription is required before order processing",
        )

    if result == "paid_order_locked":
        raise HTTPException(
            status_code=409,
            detail="A paid order cannot be cancelled here; contact support",
        )

    if result == "invalid_transition":
        raise HTTPException(
            status_code=400,
            detail="Invalid order status transition",
        )

    return serialize_order(db, result, current_user)


@router.post("/{order_id}/review", response_model=OrderResponse)
def review_order(
    order_id: int,
    transition: OrderTransition,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_pharmacist),
):
    result = crud.review_order(
        db,
        order_id,
        transition.status,
        current_user,
    )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found",
        )

    if result == "order_not_pending":
        raise HTTPException(
            status_code=409,
            detail="Order has already been reviewed",
        )

    if result == "prescription_required":
        raise HTTPException(
            status_code=409,
            detail="Approved prescription is required before order processing",
        )

    if result == "payment_required":
        raise HTTPException(status_code=409, detail="Payment required")

    if result == "invalid_transition":
        raise HTTPException(
            status_code=400,
            detail="Invalid order status transition",
        )

    return serialize_order(db, result, current_user)


@router.post("/{order_id}/ready", response_model=OrderResponse)
def mark_order_ready(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_pharmacist),
):
    result = crud.mark_order_ready(
        db,
        order_id,
        current_user,
    )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found",
        )

    if result == "order_not_processing":
        raise HTTPException(
            status_code=409,
            detail="Order is not currently being processed",
        )

    if result == "invalid_transition":
        raise HTTPException(
            status_code=400,
            detail="Invalid order status transition",
        )

    return serialize_order(db, result, current_user)

@router.post("/{order_id}/accept", response_model=OrderResponse)
def assign_courier(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_courier),
):
    result = crud.assign_courier(
        db=db,
        order_id=order_id,
        current_user=current_user,
    )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found",
        )

    if result == "order_not_ready":
        raise HTTPException(
            status_code=409,
            detail="Order is not ready for delivery",
        )

    if result == "order_already_assigned":
        raise HTTPException(
            status_code=409,
            detail="Order already has a courier",
        )

    return serialize_order(db, result, current_user)

@router.post(
    "/{order_id}/start-delivery",
    response_model=OrderResponse,
)
def start_delivery(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_courier),
):
    result = crud.start_delivery(
        db=db,
        order_id=order_id,
        current_user=current_user,
    )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found",
        )

    if result == "order_not_ready":
        raise HTTPException(
            status_code=409,
            detail="Order is not ready for delivery",
        )

    if result == "invalid_transition":
        raise HTTPException(
            status_code=400,
            detail="Invalid order status transition",
        )

    return serialize_order(db, result, current_user)


class CompleteDeliveryIn(BaseModel):
    # Required for catalog orders: the 4-digit code the patient shows the rider.
    delivery_code: str | None = Field(None, max_length=10)


class DeliveryFailedIn(BaseModel):
    reason: str = Field(pattern="^(no_answer|not_home|refused|wrong_address)$")
    note: str | None = Field(None, max_length=300)
    # The rider must try to call the patient before giving up.
    called_patient: bool


@router.post(
    "/{order_id}/complete-delivery",
    response_model=OrderResponse,
)
def complete_delivery(
    order_id: int,
    payload: CompleteDeliveryIn | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_courier),
):
    order = db.query(Order).filter(Order.id == order_id, Order.courier_id == current_user.id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    deliveries.complete(db, order, payload.delivery_code if payload else None)
    db.commit()
    db.refresh(order)
    return serialize_order(db, order, current_user)


@router.post("/{order_id}/delivery-failed", response_model=OrderResponse)
def delivery_failed(
    order_id: int,
    payload: DeliveryFailedIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_courier),
):
    if not payload.called_patient:
        raise HTTPException(status_code=422, detail="Call the patient before reporting a failed delivery")
    order = db.query(Order).filter(Order.id == order_id, Order.courier_id == current_user.id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    deliveries.fail(db, order, payload.reason, payload.note)
    db.commit()
    db.refresh(order)
    return serialize_order(db, order, current_user)
