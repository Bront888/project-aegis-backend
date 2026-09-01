from datetime import timezone, datetime

from app.medication_safety import medication_requires_prescription
from app.schemas import (
    CourierCreate,
    UserCreate,
    PharmacistCreate,
    MedicineOrder,
    UserLogin,
    PrescriptionCreate,
    PrescriptionReview
)
from sqlalchemy.orm import Session
from app.models import User, Order, Pharmacy, PharmacistProfile, CourierProfile, Prescription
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
        role="patient",
        pharmacy_id=None
    )

    db.add(db_user)
    db.commit()
    db.refresh(db_user)

    return db_user


def authenticate_user(db: Session, login_data: UserLogin):
    entering_user = (
        db.query(User)
        .filter(User.email == login_data.email)
        .first()
    )

    if entering_user is None:
        return None

    if not verify_password(
        login_data.password,
        entering_user.hashed_password,
    ):
        return None

    if entering_user.role != login_data.role:
        return None

    if entering_user.role == "pharmacist":
        profile = (
            db.query(PharmacistProfile)
            .filter(PharmacistProfile.user_id == entering_user.id)
            .first()
        )

        if profile is None or profile.verification_status != "verified":
            return None

    if entering_user.role == "courier":
        profile = (
            db.query(CourierProfile)
            .filter(CourierProfile.user_id == entering_user.id)
            .first()
        )

        if profile is None or profile.verification_status != "verified":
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
        prescription_required=medication_requires_prescription(order.medicine_name)
    )

    db.add(db_order)
    db.commit()
    db.refresh(db_order)

    return db_order


def create_prescription(
    db: Session,
    prescription_data: PrescriptionCreate,
    current_user: User,
):
    order = (
        db.query(Order)
        .filter(
            Order.id == prescription_data.order_id,
            Order.patient_id == current_user.id,
        )
        .first()
    )

    if order is None:
        return None

    existing_prescription = (
        db.query(Prescription)
        .filter(Prescription.order_id == order.id)
        .first()
    )

    if existing_prescription is not None:
        return "prescription_exists"

    db_prescription = Prescription(
        patient_id=current_user.id,
        order_id=order.id,
        document_reference=prescription_data.document_reference,
    )

    db.add(db_prescription)
    db.commit()
    db.refresh(db_prescription)

    return db_prescription


def review_prescription(
    db: Session,
    prescription_id: int,
    review_data: PrescriptionReview,
    current_user: User,
):
    prescription = (
        db.query(Prescription)
        .join(Order, Prescription.order_id == Order.id)
        .filter(
            Prescription.id == prescription_id,
            Order.pharmacy_id == current_user.pharmacy_id,
        )
        .first()
    )

    if prescription is None:
        return None

    if prescription.status != "pending_review":
        return "prescription_already_reviewed"

    if review_data.status not in {"approved", "rejected"}:
        return "invalid_prescription_status"

    prescription.status = review_data.status
    prescription.reviewed_by = current_user.id
    prescription.reviewed_at = datetime.now(timezone.utc)
    prescription.review_notes = review_data.review_notes

    db.commit()
    db.refresh(prescription)

    return prescription


def create_pharmacist(db: Session, pharmacist_data: PharmacistCreate):
    pharmacy = db.query(Pharmacy).filter(
        Pharmacy.id == pharmacist_data.pharmacy_id
    ).first()
    if pharmacy is None:
        return "pharmacy_not_found"

    existing_user = db.query(User).filter(
        (User.email == pharmacist_data.email)
        | (User.phone_number == pharmacist_data.phone_number)
    ).first()
    existing_profile = db.query(PharmacistProfile).filter(
        (PharmacistProfile.pcn_number == pharmacist_data.pcn_number)
        | (PharmacistProfile.license_number == pharmacist_data.license_number)
    ).first()
    if existing_user is not None or existing_profile is not None:
        return "user_or_profile_exists"

    user = User(
        full_name=pharmacist_data.full_name,
        email=pharmacist_data.email,
        phone_number=pharmacist_data.phone_number,
        date_of_birth=pharmacist_data.date_of_birth,
        residential_address=pharmacist_data.residential_address,
        profile_picture=pharmacist_data.profile_picture,
        hashed_password=hash_password(pharmacist_data.password),
        role="pharmacist",
        pharmacy_id=pharmacist_data.pharmacy_id,
    )
    db.add(user)
    db.flush()

    pharmacist_profile = PharmacistProfile(
        user_id=user.id,
        pcn_number=pharmacist_data.pcn_number,
        license_number=pharmacist_data.license_number,
        license_expiry_date=pharmacist_data.license_expiry_date,
        professional_document=pharmacist_data.professional_document,
        government_id_type=pharmacist_data.government_id_type,
        government_id_number=pharmacist_data.government_id_number,
        government_id_document=pharmacist_data.government_id_document,
        pharmacy_id=pharmacist_data.pharmacy_id,
        professional_position=pharmacist_data.professional_position,
        emergency_contact_name=pharmacist_data.emergency_contact_name,
        emergency_contact_relationship=pharmacist_data.emergency_contact_relationship,
        emergency_contact_phone=pharmacist_data.emergency_contact_phone,
    )
    db.add(pharmacist_profile)
    db.commit()
    db.refresh(user)

    return user


def create_courier(db: Session, courier_data: CourierCreate):
    existing_user = db.query(User).filter(
        (User.email == courier_data.email)
        | (User.phone_number == courier_data.phone_number)
    ).first()

    existing_profile = db.query(CourierProfile).filter(
        CourierProfile.driver_license_number
        == courier_data.driver_license_number
    ).first()

    if existing_user is not None or existing_profile is not None:
        return "user_or_profile_exists"

    user = User(
        full_name=courier_data.full_name,
        email=courier_data.email,
        phone_number=courier_data.phone_number,
        date_of_birth=courier_data.date_of_birth,
        residential_address=courier_data.residential_address,
        profile_picture=courier_data.profile_picture,
        hashed_password=hash_password(courier_data.password),
        role="courier",
        pharmacy_id=None,
    )

    db.add(user)
    db.flush()

    courier_profile = CourierProfile(
        user_id=user.id,
        government_id_type=courier_data.government_id_type,
        government_id_number=courier_data.government_id_number,
        government_id_document=courier_data.government_id_document,
        profile_document=courier_data.profile_document,
        vehicle_type=courier_data.vehicle_type,
        vehicle_registration_number=courier_data.vehicle_registration_number,
        driver_license_number=courier_data.driver_license_number,
        driver_license_expiry_date=courier_data.driver_license_expiry_date,
        driver_license_document=courier_data.driver_license_document,
        delivery_coverage_area=courier_data.delivery_coverage_area,
        emergency_contact_name=courier_data.emergency_contact_name,
        emergency_contact_relationship=courier_data.emergency_contact_relationship,
        emergency_contact_phone=courier_data.emergency_contact_phone,
    )

    db.add(courier_profile)
    db.commit()
    db.refresh(user)

    return user


def transition_order(db: Session, order_id: int, target_status: str, current_user: User):
    order = db.query(Order).filter(
        Order.id == order_id,
        Order.patient_id == current_user.id,
    ).first()

    if order is None:
        return None

    if not is_valid_transition(order.status, target_status):
        return "invalid_transition"

    if target_status == "processing" and order.prescription_required:
        prescription = (
            db.query(Prescription)
            .filter(
                Prescription.order_id == order.id,
                Prescription.status == "approved",
            )
            .first()
        )

        if prescription is None:
            return "prescription_required"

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


def review_order(
    db: Session,
    order_id: int,
    target_status: str,
    current_user: User,
):
    order = (
        db.query(Order)
        .filter(
            Order.id == order_id,
            Order.pharmacy_id == current_user.pharmacy_id,
        )
        .first()
    )

    if order is None:
        return None

    if order.status != "pending":
        return "order_not_pending"

    if target_status == "processing" and order.prescription_required:
        prescription = (
            db.query(Prescription)
            .filter(
                Prescription.order_id == order.id,
                Prescription.status == "approved",
            )
            .first()
        )

        if prescription is None:
            return "prescription_required"

    if not is_valid_transition(order.status, target_status):
        return "invalid_transition"

    order.status = target_status

    db.commit()
    db.refresh(order)

    return order


def assign_courier(
    db: Session,
    order_id: int,
    current_user: User,
):
    order = (
        db.query(Order)
        .filter(Order.id == order_id)
        .first()
    )

    if order is None:
        return None

    if order.status != "ready_for_delivery":
        return "order_not_ready"

    if order.courier_id is not None:
        return "order_already_assigned"

    order.courier_id = current_user.id

    db.commit()
    db.refresh(order)

    return order


def start_delivery(
    db: Session,
    order_id: int,
    current_user: User,
):
    order = (
        db.query(Order)
        .filter(
            Order.id == order_id,
            Order.courier_id == current_user.id,
        )
        .first()
    )

    if order is None:
        return None

    if order.status != "ready_for_delivery":
        return "order_not_ready"

    if not is_valid_transition(order.status, "out_for_delivery"):
        return "invalid_transition"

    order.status = "out_for_delivery"

    db.commit()
    db.refresh(order)

    return order


def complete_delivery(
    db: Session,
    order_id: int,
    current_user: User,
):
    order = (
        db.query(Order)
        .filter(
            Order.id == order_id,
            Order.courier_id == current_user.id,
        )
        .first()
    )

    if order is None:
        return None

    if order.status != "out_for_delivery":
        return "order_not_out_for_delivery"

    if not is_valid_transition(order.status, "delivered"):
        return "invalid_transition"

    order.status = "delivered"

    db.commit()
    db.refresh(order)

    return order