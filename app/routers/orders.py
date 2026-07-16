from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from app.dependencies import get_db
from app.models import Order
from app.schemas import MedicineOrder
from app import crud

router = APIRouter()

@router.post("/orders")
def create_order(order: MedicineOrder, db: Session = Depends(get_db)):
    return crud.create_order(db=db, order=order)




@router.get("/orders")
def get_orders(db: Session = Depends(get_db)):
    orders = db.query(Order).all()

    return orders




@router.get("/orders/{order_id}")
def get_order(order_id: int, db: Session = Depends(get_db)):
    order = db.query(Order).filter(Order.id == order_id).first()

    if order is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )
    return order




@router.put("/orders/{order_id}")
def update_order(order_id: int, order: MedicineOrder, db: Session = Depends(get_db)):
    order_to_update = db.query(Order).filter(Order.id == order_id).first()

    if order_to_update is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )
    
    order_to_update.medicine_name = order.medicine_name
    order_to_update.quantity = order.quantity
    db.commit()
    db.refresh(order_to_update)
    return order_to_update




@router.delete("/orders/{order_id}")
def delete_order(order_id: int, db: Session = Depends(get_db)):
    order_to_delete = db.query(Order).filter(Order.id == order_id).first()

    if order_to_delete is None:
        raise HTTPException(
            status_code= 404,
            detail= "Order not found"
        )
    
    db.delete(order_to_delete)
    db.commit()
    # db.close()  # Don't close the session as it's managed by the dependency

    return {"message": "Order deleted successfully"}