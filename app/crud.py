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