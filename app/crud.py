from app.schemas import MedicineOrder
from sqlalchemy.orm import Session
from app.models import Order


def create_order(db: Session, order: MedicineOrder, ):
    db_order = Order(
        medicine_name=order.medicine_name,
        quantity=order.quantity
    )

    
    # Here you would typically add the order to the database
    db.add(db_order)
    db.commit()
    db.refresh(db_order)
    
    return db_order


def get_orders(db: Session):
    orders = db.query(Order).all()

    return orders


def get_order(db: Session, order_id: int):
    order = db.query(Order).filter(Order.id == order_id).first()

    return order


def update_order(db: Session, order_id: int, order: MedicineOrder):
    order_to_update = db.query(Order).filter(Order.id == order_id).first()

    
    order_to_update.medicine_name = order.medicine_name
    order_to_update.quantity = order.quantity

    db.commit()
    db.refresh(order_to_update)
    return order_to_update


def delete_order(db: Session, order_id: int):
    order_to_delete = db.query(Order).filter(Order.id == order_id).first()
    
    db.delete(order_to_delete)
    db.commit()
    # db.close()  # Don't close the session as it's managed by the dependency

    return {"message": "Order deleted successfully"}


# def create_user(db: Session, user):