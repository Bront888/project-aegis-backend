from datetime import timezone, datetime

from app.medication_safety import medication_requires_prescription
from app.prescription_state import is_valid_prescription_transition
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
from app.models import User, Order, Pharmacy, PharmacistProfile, CourierProfile, Prescription, PrescriptionAudit
from app.security import hash_password, verify_password
from app.order_state import is_valid_transition


def create_user(db: Session, user_data: UserCreate):
    existing_user = db.query(User).filter(User.email == user_data.email).first()
    if existing_user is not None:
        return None
    hashed = hash_password(user_data.password)
    db_user = User(full_name=user_data.full_name, email=user_data.email, phone_number=user_data.phone_number, hashed_password=hashed, role="patient", pharmacy_id=None)
    db.add(db_user); db.commit(); db.refresh(db_user)
    return db_user


def authenticate_user(db: Session, login_data: UserLogin):
    entering_user = db.query(User).filter(User.email == login_data.email).first()
    if entering_user is None:
        return None
    if not verify_password(login_data.password, entering_user.hashed_password):
        return None
    if entering_user.role != login_data.role:
        return None
    if entering_user.role == "pharmacist":
        profile = db.query(PharmacistProfile).filter(PharmacistProfile.user_id == entering_user.id).first()
        if profile is None or profile.verification_status != "verified":
            return None
    if entering_user.role == "courier":
        profile = db.query(CourierProfile).filter(CourierProfile.user_id == entering_user.id).first()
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
        prescription_required=medication_requires_prescription(order.medicine_name),
    )
    db.add(db_order); db.commit(); db.refresh(db_order)
    return db_order


def create_prescription(db: Session, prescription_data: PrescriptionCreate, current_user: User):
    order = db.query(Order).filter(Order.id == prescription_data.order_id, Order.patient_id == current_user.id).first()
    if order is None:
        return None
    existing_prescription = db.query(Prescription).filter(Prescription.order_id == order.id).first()
    if existing_prescription is not None:
        return "prescription_exists"

    db_prescription = Prescription(
        patient_id=current_user.id,
        order_id=order.id,
        document_reference=prescription_data.document_reference,
    )
    db.add(db_prescription)
    db.flush()

    audit = PrescriptionAudit(
        prescription_id=db_prescription.id,
        action="submitted",
        status=db_prescription.status,
        performed_by=current_user.id,
        notes=None,
    )
    db.add(audit)
    db.commit()
    db.refresh(db_prescription)
    return db_prescription


def review_prescription(db: Session, prescription_id: int, review_data: PrescriptionReview, current_user: User):
    prescription = (
        db.query(Prescription)
        .join(Order, Prescription.order_id == Order.id)
        .filter(Prescription.id == prescription_id, Order.pharmacy_id == current_user.pharmacy_id)
        .first()
    )
    if prescription is None:
        return None
    if not is_valid_prescription_transition(prescription.status, review_data.status):
        if prescription.status in {"approved", "rejected"}:
            return "prescription_already_reviewed"
        return "invalid_prescription_status"
    prescription.status = review_data.status
    prescription.reviewed_by = current_user.id
    prescription.reviewed_at = datetime.now(timezone.utc)
    prescription.review_notes = review_data.review_notes
    db.commit(); db.refresh(prescription)
    return prescription
