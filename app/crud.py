from app.schemas import UserCreate, MedicineOrder, UserLogin
from sqlalchemy.orm import Session
from app.models import User, Order, Pharmacy
from app.security import hash_password, verify_password
from app.order_state import is_valid_transition



def create_user(db: Session, user_data: UserCreate):
    existing_user = db.query(User).filter(User.email == user_data.email).first()

    if existing_user is not None:
        return None

    hashed = hash_password(user_data.password)

    db_user = User(
        full_name=user_data.full_name,
        email=user_data.email,
        phone_number=user_data.phone_number,
        hashed_password=hashed,
        role="patient",  # Default role for new users
        pharmacy_id=None  # Default to None; can be set later if needed
    )

    db.add(db_user)
    db.commit()
    db.refresh(db_user)

    return db_user


def authenticate_user(db:Session, login_data: UserLogin):
    entering_user = db.query(User).filter(User.email == login_data.email).first()
    if entering_user is None:
        return None
    

    if not verify_password(login_data.password,  entering_user.hashed_password):
        return None
    

    return entering_user


def create_order(db: Session, order: MedicineOrder, current_user: User):
    pharmacy = db.query(Pharmacy).filter(Pharmacy.id == order.pharmacy_id).first()
    if pharmacy is None:
        return None

    db_order = Order(
        pharmacy_id=order.pharmacy_id,
        patient_id=current_user.id,
        medicine_name=order.medicine_name,
        quantity=order.quantity,
    )

    
    # Here you would typically add the order to the database
    db.add(db_order)
    db.commit()
    db.refresh(db_order)
    
    return db_order


def transition_order(db: Session, order_id: int, target_status: str, current_user: User):
    order = db.query(Order).filter(
        Order.id == order_id,
        Order.patient_id == current_user.id,
    ).first()

    if order is None:
        return None

    if not is_valid_transition(order.status, target_status):
        return "invalid_transition"

    order.status = target_status

    db.commit()
    db.refresh(order)

    return order


def get_orders(db: Session, current_user: User):
    if current_user.role == "admin":
        return db.query(Order).all()

    return (
        db.query(Order)
        .filter(Order.patient_id == current_user.id)
        .all()
    )


def get_order(db: Session, order_id: int, current_user: User):
    if current_user.role == "admin":
        return (
            db.query(Order)
            .filter(Order.id == order_id)
            .first()
        )

    return (
        db.query(Order)
        .filter(
            Order.patient_id == current_user.id,
            Order.id == order_id
        )
        .first()
    )


def update_order(db: Session, order_id: int, order: MedicineOrder, current_user: User):
    order_to_update = db.query(Order).filter(Order.patient_id == current_user.id, Order.id == order_id).first()
    if order_to_update is None:
        return None

    if order_to_update.status != "pending":
        return "order_locked"

    order_to_update.medicine_name = order.medicine_name
    order_to_update.quantity = order.quantity

    db.commit()
    db.refresh(order_to_update)
    return order_to_update


def delete_order(db: Session, order_id: int, current_user: User):
    order_to_delete = db.query(Order).filter(Order.patient_id == current_user.id, Order.id == order_id).first()
    if order_to_delete is None:
        return None

    db.delete(order_to_delete)
    db.commit()
    return {"message": "Order deleted successfully"}


# def create_user(db: Session, user):