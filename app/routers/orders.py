from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from app.dependencies import get_db
from app.schemas import MedicineOrder, OrderResponse, OrderTransition, MessageResponse
from app import crud
from app.security import get_verified_active_user, require_verified_pharmacist, require_verified_courier
from app.models import User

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
    
    return created_order


@router.get("", response_model=list[OrderResponse])
def get_orders(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_verified_active_user),
):
    return crud.get_orders(db, current_user)


@router.get("/history", response_model=list[OrderResponse])
def get_courier_delivery_history(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_courier),
):
    return crud.get_courier_delivery_history(db, current_user)


@router.get("/{order_id}", response_model=OrderResponse)
def get_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_verified_active_user),
):
    order = crud.get_order(db, order_id, current_user)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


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

    return order_to_update


@router.delete("/{order_id}", response_model=MessageResponse)
def delete_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_verified_active_user),
):
    order_to_delete = crud.delete_order(db, order_id, current_user)
    if order_to_delete is None:
        raise HTTPException(status_code=404, detail="Order not found")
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

    if result == "invalid_transition":
        raise HTTPException(
            status_code=400,
            detail="Invalid order status transition",
        )

    return result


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

    if result == "invalid_transition":
        raise HTTPException(
            status_code=400,
            detail="Invalid order status transition",
        )

    return result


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

    return result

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

    return result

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

    return result


@router.post(
    "/{order_id}/complete-delivery",
    response_model=OrderResponse,
)
def complete_delivery(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_courier),
):
    result = crud.complete_delivery(
        db=db,
        order_id=order_id,
        current_user=current_user,
    )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found",
        )

    if result == "order_not_out_for_delivery":
        raise HTTPException(
            status_code=409,
            detail="Order is not out for delivery",
        )

    if result == "invalid_transition":
        raise HTTPException(
            status_code=400,
            detail="Invalid order status transition",
        )

    return result
