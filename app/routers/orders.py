from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from app.dependencies import get_db
from app.schemas import MedicineOrder, OrderResponse, MessageResponse
from app import crud
from app.security import get_current_active_user, require_role
from app.models import User

router = APIRouter()

@router.post("/orders", response_model=OrderResponse, status_code=201)
def create_order(
    order: MedicineOrder,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return crud.create_order(db=db, order=order)




@router.get("/orders", response_model=list[OrderResponse])
def get_orders(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    orders = crud.get_orders(db)
    return orders




@router.get("/orders/{order_id}", response_model=OrderResponse)
def get_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    order = crud.get_order(db, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


@router.get("/orders/test/pharmacist")
def test_pharmacist_access(current_user: User = Depends(require_role("pharmacist")),):
    return {
        "message": "Pharmacist acces granted",
        "user": current_user.email,
        "role": current_user.role
    }


@router.put("/orders/{order_id}", response_model=OrderResponse)
def update_order(
    order_id: int,
    order: MedicineOrder,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    order_to_update = crud.update_order(db, order_id, order)
    if order_to_update is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order_to_update




@router.delete("/orders/{order_id}", response_model=MessageResponse)
def delete_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    order_to_delete = crud.delete_order(db, order_id)
    if order_to_delete is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return MessageResponse(message="Order deleted successfully")

