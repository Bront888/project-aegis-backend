from datetime import timezone, datetime

from app.medication_safety import medication_requires_prescription
from app.prescription_state import is_valid_prescription_transition
from app.schemas import (
    CourierCreate,
    UserCreate,
    UserUpdate,
    PharmacistCreate,
    MedicineOrder,
    UserLogin,
    PrescriptionCreate,
    PrescriptionReview,
    CareUpdateCreate,
)
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.models import (
    User,
    Order,
    Pharmacy,
    PharmacistProfile,
    CourierProfile,
    ProfessionalVerificationAudit,
    Prescription,
    PrescriptionAudit,
    CareUpdate,
    CourierEarningPolicy,
    CourierEarning,
    CourierLedgerEntry,
)
from app.security import hash_password, verify_password
from app.order_state import is_valid_transition
from app.checkout import has_successful_payment, reject_and_release
from app.verification import is_valid_verification_transition


def create_user(db: Session, user_data: UserCreate):
    existing_user = db.query(User).filter(User.email == user_data.email).first()
    if existing_user is not None:
        return None
    db_user = User(
        full_name=user_data.full_name,
        email=user_data.email,
        phone_number=user_data.phone_number,
        profile_picture=user_data.profile_picture,
        hashed_password=hash_password(user_data.password),
        role="patient",
        pharmacy_id=None,
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return db_user


def authenticate_user(db: Session, login_data: UserLogin):
    entering_user = db.query(User).filter(User.email == login_data.email).first()
    if entering_user is None or not verify_password(
        login_data.password,
        entering_user.hashed_password,
    ):
        return None
    # role is optional (the database is authoritative); when a client does
    # send one, it must match the account's actual role.
    if login_data.role is not None and entering_user.role != login_data.role:
        return None
    # Pending/rejected pharmacists and couriers can sign in so they can see
    # their application status. Operational access (orders, prescriptions,
    # payments, deliveries) is enforced per-endpoint through
    # get_verified_active_user / require_verified_*.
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
    if db.query(Prescription).filter(Prescription.order_id == order.id).first():
        return "prescription_exists"
    db_prescription = Prescription(
        patient_id=current_user.id,
        order_id=order.id,
        document_reference=prescription_data.document_reference,
    )
    db.add(db_prescription)
    db.flush()
    db.add(
        PrescriptionAudit(
            prescription_id=db_prescription.id,
            action="submitted",
            status=db_prescription.status,
            performed_by=current_user.id,
            notes=None,
        )
    )
    db.commit()
    db.refresh(db_prescription)
    return db_prescription


def get_prescription_for_order(
    db: Session,
    order_id: int,
    current_user: User,
):
    prescription = (
        db.query(Prescription)
        .join(Order, Prescription.order_id == Order.id)
        .filter(Prescription.order_id == order_id)
        .first()
    )
    if prescription is None:
        return None

    if current_user.role == "admin":
        return prescription

    if current_user.role == "patient":
        return prescription if prescription.patient_id == current_user.id else None

    if current_user.role == "pharmacist":
        order = db.query(Order).filter(Order.id == order_id).first()
        if order is not None and order.pharmacy_id == current_user.pharmacy_id:
            return prescription
        return "forbidden"

    return "forbidden"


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
    if not is_valid_prescription_transition(
        prescription.status,
        review_data.status,
    ):
        if prescription.status in {"approved", "rejected"}:
            return "prescription_already_reviewed"
        return "invalid_prescription_status"
    prescription.status = review_data.status
    prescription.reviewed_by = current_user.id
    prescription.reviewed_at = datetime.now(timezone.utc)
    prescription.review_notes = review_data.review_notes
    db.add(
        PrescriptionAudit(
            prescription_id=prescription.id,
            action="reviewed",
            status=prescription.status,
            performed_by=current_user.id,
            notes=review_data.review_notes,
        )
    )
    if prescription.status == "rejected":
        # Catalog orders are approve-then-pay: a rejected prescription ends
        # the order and returns its stock. Nothing was paid, so no refund.
        order = db.query(Order).filter(Order.id == prescription.order_id).first()
        if order is not None and order.total_kobo is not None and order.status == "pending":
            reject_and_release(db, order, "Prescription rejected")
    db.commit()
    db.refresh(prescription)
    return prescription


def get_prescription_audit(
    db: Session,
    prescription_id: int,
    current_user: User,
):
    prescription = (
        db.query(Prescription)
        .join(Order, Prescription.order_id == Order.id)
        .filter(Prescription.id == prescription_id)
        .first()
    )
    if prescription is None:
        return None
    audit_query = (
        db.query(PrescriptionAudit)
        .filter(PrescriptionAudit.prescription_id == prescription_id)
        .order_by(PrescriptionAudit.created_at.asc(), PrescriptionAudit.id.asc())
    )
    if current_user.role == "admin":
        return audit_query.all()
    if current_user.role == "patient" and prescription.patient_id == current_user.id:
        return audit_query.all()
    if current_user.role == "pharmacist":
        order = db.query(Order).filter(Order.id == prescription.order_id).first()
        if order is not None and order.pharmacy_id == current_user.pharmacy_id:
            return audit_query.all()
    return "forbidden"


def get_verification_state(db: Session, user: User):
    """(status, rejection_reason) for pharmacists/couriers, else None."""
    if user.role == "pharmacist":
        profile = db.query(PharmacistProfile).filter(PharmacistProfile.user_id == user.id).first()
    elif user.role == "courier":
        profile = db.query(CourierProfile).filter(CourierProfile.user_id == user.id).first()
    else:
        return None
    if profile is None:
        return None

    reason = None
    if profile.verification_status == "rejected":
        latest = (
            db.query(ProfessionalVerificationAudit)
            .filter(
                ProfessionalVerificationAudit.professional_user_id == user.id,
                ProfessionalVerificationAudit.new_status == "rejected",
            )
            .order_by(ProfessionalVerificationAudit.id.desc())
            .first()
        )
        reason = latest.rejection_reason if latest else None
    return profile.verification_status, reason


def get_user_profile(db: Session, current_user: User):
    return db.query(User).filter(User.id == current_user.id).first()


def update_user_profile(
    db: Session,
    profile_data: UserUpdate,
    current_user: User,
):
    if (
        profile_data.phone_number is not None
        and profile_data.phone_number != current_user.phone_number
        and db.query(User)
        .filter(User.phone_number == profile_data.phone_number)
        .first()
        is not None
    ):
        return "phone_exists"

    for field in (
        "full_name",
        "phone_number",
        "date_of_birth",
        "residential_address",
        "profile_picture",
    ):
        value = getattr(profile_data, field)
        if value is not None:
            setattr(current_user, field, value)

    db.commit()
    db.refresh(current_user)
    return current_user


def get_care_updates(db: Session, current_user: User):
    return (
        db.query(CareUpdate)
        .filter(CareUpdate.patient_id == current_user.id)
        .order_by(CareUpdate.created_at.desc(), CareUpdate.id.desc())
        .all()
    )


def create_care_update(
    db: Session,
    update_data: CareUpdateCreate,
):
    patient = (
        db.query(User)
        .filter(User.id == update_data.patient_id, User.role == "patient")
        .first()
    )
    if patient is None:
        return None
    care_update = CareUpdate(
        patient_id=patient.id,
        title=update_data.title,
        message=update_data.message,
    )
    db.add(care_update)
    db.commit()
    db.refresh(care_update)
    return care_update


def create_pharmacist(db: Session, pharmacist_data: PharmacistCreate):
    pharmacy = db.query(Pharmacy).filter(
        Pharmacy.id == pharmacist_data.pharmacy_id
    ).first()
    if pharmacy is None:
        return "pharmacy_not_found"
    if (
        db.query(User)
        .filter(
            (User.email == pharmacist_data.email)
            | (User.phone_number == pharmacist_data.phone_number)
        )
        .first()
        is not None
        or db.query(PharmacistProfile)
        .filter(
            (PharmacistProfile.pcn_number == pharmacist_data.pcn_number)
            | (PharmacistProfile.license_number == pharmacist_data.license_number)
        )
        .first()
        is not None
    ):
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
    db.add(
        PharmacistProfile(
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
    )
    db.commit()
    db.refresh(user)
    return user


def create_courier(db: Session, courier_data: CourierCreate):
    if (
        db.query(User)
        .filter(
            (User.email == courier_data.email)
            | (User.phone_number == courier_data.phone_number)
        )
        .first()
        is not None
        or db.query(CourierProfile)
        .filter(
            CourierProfile.driver_license_number
            == courier_data.driver_license_number
        )
        .first()
        is not None
    ):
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
    db.add(
        CourierProfile(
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
    )
    db.commit()
    db.refresh(user)
    return user


def get_courier_profile(db: Session, current_user: User):
    return (
        db.query(User, CourierProfile)
        .join(CourierProfile, CourierProfile.user_id == User.id)
        .filter(User.id == current_user.id, User.role == "courier")
        .first()
    )


def get_pending_pharmacists(db: Session):
    return (
        db.query(User, PharmacistProfile)
        .join(PharmacistProfile, PharmacistProfile.user_id == User.id)
        .filter(
            User.role == "pharmacist",
            PharmacistProfile.verification_status == "pending",
        )
        .order_by(PharmacistProfile.id.asc())
        .all()
    )


def get_admin_couriers(db: Session):
    active_order_counts = (
        db.query(
            Order.courier_id.label("courier_id"),
            func.count(Order.id).label("active_order_count"),
        )
        .filter(Order.status.notin_({"delivered", "cancelled"}))
        .group_by(Order.courier_id)
        .subquery()
    )

    return (
        db.query(
            User,
            CourierProfile,
            func.coalesce(active_order_counts.c.active_order_count, 0).label(
                "active_order_count"
            ),
        )
        .join(CourierProfile, CourierProfile.user_id == User.id)
        .outerjoin(
            active_order_counts,
            active_order_counts.c.courier_id == User.id,
        )
        .filter(User.role == "courier")
        .order_by(User.id.asc())
        .all()
    )


def get_pending_couriers(db: Session):
    return (
        db.query(User, CourierProfile)
        .join(CourierProfile, CourierProfile.user_id == User.id)
        .filter(User.role == "courier", CourierProfile.verification_status == "pending")
        .order_by(CourierProfile.id.asc())
        .all()
    )


def get_pharmacist_verification(db: Session, user_id: int):
    return (
        db.query(User, PharmacistProfile)
        .join(PharmacistProfile, PharmacistProfile.user_id == User.id)
        .filter(User.id == user_id, User.role == "pharmacist")
        .first()
    )


def get_courier_verification(db: Session, user_id: int):
    return (
        db.query(User, CourierProfile)
        .join(CourierProfile, CourierProfile.user_id == User.id)
        .filter(User.id == user_id, User.role == "courier")
        .first()
    )


def get_admin_courier_operations(db: Session, user_id: int):
    result = get_courier_verification(db, user_id)
    if result is None:
        return None

    user, profile = result
    active_orders = (
        db.query(Order, User, Pharmacy)
        .join(User, User.id == Order.patient_id)
        .join(Pharmacy, Pharmacy.id == Order.pharmacy_id)
        .filter(
            Order.courier_id == user_id,
            Order.status.notin_(["delivered", "cancelled"]),
        )
        .order_by(Order.id.desc())
        .all()
    )
    history = get_professional_verification_history(db, user_id, "courier")
    return user, profile, active_orders, history


def decide_professional_verification(
    db: Session,
    user_id: int,
    role: str,
    target_status: str,
    performed_by: int,
    rejection_reason: str | None = None,
):
    if role == "pharmacist":
        result = get_pharmacist_verification(db, user_id)
    elif role == "courier":
        result = get_courier_verification(db, user_id)
    else:
        return "unsupported_role"

    if result is None:
        return None

    user, profile = result
    previous_status = profile.verification_status
    if not is_valid_verification_transition(previous_status, target_status):
        return "invalid_transition"

    if target_status == "rejected" and not rejection_reason:
        return "rejection_reason_required"

    profile.verification_status = target_status
    audit = ProfessionalVerificationAudit(
        professional_user_id=user.id,
        professional_role=role,
        previous_status=previous_status,
        new_status=target_status,
        performed_by=performed_by,
        rejection_reason=rejection_reason if target_status == "rejected" else None,
    )
    db.add(audit)
    db.commit()
    db.refresh(profile)
    return user, profile


def get_professional_verification_history(db: Session, user_id: int, role: str):
    if role not in {"pharmacist", "courier"}:
        return "unsupported_role"
    return (
        db.query(ProfessionalVerificationAudit)
        .filter(
            ProfessionalVerificationAudit.professional_user_id == user_id,
            ProfessionalVerificationAudit.professional_role == role,
        )
        .order_by(
            ProfessionalVerificationAudit.created_at.asc(),
            ProfessionalVerificationAudit.id.asc(),
        )
        .all()
    )


def transition_order(db: Session, order_id: int, target_status: str, current_user: User):
    order = db.query(Order).filter(
        Order.id == order_id,
        Order.patient_id == current_user.id,
    ).first()
    if order is None:
        return None
    if not is_valid_transition(order.status, target_status):
        return "invalid_transition"
    if order.total_kobo is not None:
        # Catalog orders: a patient may only cancel, and only before paying.
        # Moving to processing is the pharmacist's decision.
        if target_status != "rejected":
            return "invalid_transition"
        if has_successful_payment(db, order.id):
            return "paid_order_locked"
        reject_and_release(db, order, "Cancelled by patient")
        db.commit()
        db.refresh(order)
        return order
    if (
        target_status == "processing"
        and order.prescription_required
        and db.query(Prescription)
        .filter(
            Prescription.order_id == order.id,
            Prescription.status == "approved",
        )
        .first()
        is None
    ):
        return "prescription_required"
    order.status = target_status
    db.commit()
    db.refresh(order)
    return order


def get_orders(db: Session, current_user: User):
    if current_user.role == "admin":
        return db.query(Order).all()
    if current_user.role == "pharmacist":
        return db.query(Order).filter(Order.pharmacy_id == current_user.pharmacy_id).all()
    if current_user.role == "courier":
        return (
            db.query(Order)
            .filter(
                ((Order.status == "ready_for_delivery") & (Order.courier_id.is_(None)))
                | (Order.courier_id == current_user.id)
            )
            .all()
        )
    return db.query(Order).filter(Order.patient_id == current_user.id).all()


def get_courier_delivery_history(db: Session, current_user: User):
    if current_user.role != "courier":
        return []
    return (
        db.query(Order)
        .filter(
            Order.courier_id == current_user.id,
            Order.status == "delivered",
        )
        .order_by(Order.id.desc())
        .all()
    )


def get_order(db: Session, order_id: int, current_user: User):
    if current_user.role == "admin":
        return db.query(Order).filter(Order.id == order_id).first()
    if current_user.role == "pharmacist":
        return db.query(Order).filter(
            Order.id == order_id,
            Order.pharmacy_id == current_user.pharmacy_id,
        ).first()
    if current_user.role == "courier":
        return db.query(Order).filter(
            Order.id == order_id,
            (
                ((Order.status == "ready_for_delivery") & (Order.courier_id.is_(None)))
                | (Order.courier_id == current_user.id)
            ),
        ).first()
    return db.query(Order).filter(
        Order.patient_id == current_user.id,
        Order.id == order_id,
    ).first()


def update_order(db: Session, order_id: int, order: MedicineOrder, current_user: User):
    order_to_update = db.query(Order).filter(
        Order.patient_id == current_user.id,
        Order.id == order_id,
    ).first()
    if order_to_update is None:
        return None
    if order_to_update.status != "pending" or order_to_update.total_kobo is not None:
        return "order_locked"
    order_to_update.medicine_name = order.medicine_name
    order_to_update.quantity = order.quantity
    db.commit()
    db.refresh(order_to_update)
    return order_to_update


def delete_order(db: Session, order_id: int, current_user: User):
    order_to_delete = db.query(Order).filter(
        Order.patient_id == current_user.id,
        Order.id == order_id,
    ).first()
    if order_to_delete is None:
        return None
    if order_to_delete.total_kobo is not None:
        return "order_locked"
    db.delete(order_to_delete)
    db.commit()
    return {"message": "Order deleted successfully"}


def review_order(db: Session, order_id: int, target_status: str, current_user: User):
    order = db.query(Order).filter(
        Order.id == order_id,
        Order.pharmacy_id == current_user.pharmacy_id,
    ).first()
    if order is None:
        return None
    if order.status != "pending":
        return "order_not_pending"
    if (
        target_status == "processing"
        and order.prescription_required
        and db.query(Prescription)
        .filter(
            Prescription.order_id == order.id,
            Prescription.status == "approved",
        )
        .first()
        is None
    ):
        return "prescription_required"
    if not is_valid_transition(order.status, target_status):
        return "invalid_transition"
    if order.total_kobo is not None:
        if target_status == "processing" and not has_successful_payment(db, order.id):
            return "payment_required"
        if target_status == "rejected":
            reject_and_release(db, order)
            db.commit()
            db.refresh(order)
            return order
    order.status = target_status
    db.commit()
    db.refresh(order)
    return order


def mark_order_ready(db: Session, order_id: int, current_user: User):
    order = db.query(Order).filter(
        Order.id == order_id,
        Order.pharmacy_id == current_user.pharmacy_id,
    ).first()
    if order is None:
        return None
    if order.status != "processing":
        return "order_not_processing"
    if not is_valid_transition(order.status, "ready_for_delivery"):
        return "invalid_transition"
    order.status = "ready_for_delivery"
    db.commit()
    db.refresh(order)
    return order


def assign_courier(db: Session, order_id: int, current_user: User):
    order = db.query(Order).filter(Order.id == order_id).first()
    if order is None:
        return None
    if order.status != "ready_for_delivery":
        return "order_not_ready"
    if order.courier_id is not None:
        return "order_already_assigned"
    # Atomic claim: two riders accepting at once cannot both win.
    claimed = (
        db.query(Order)
        .filter(Order.id == order_id, Order.status == "ready_for_delivery", Order.courier_id.is_(None))
        .update({Order.courier_id: current_user.id}, synchronize_session=False)
    )
    db.commit()
    if claimed != 1:
        return "order_already_assigned"
    db.refresh(order)
    return order


def start_delivery(db: Session, order_id: int, current_user: User):
    order = db.query(Order).filter(
        Order.id == order_id,
        Order.courier_id == current_user.id,
    ).first()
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


COURIER_DEFAULT_EARNING_KOBO = 50_000


def get_active_courier_earning_policy(db: Session):
    policy = (
        db.query(CourierEarningPolicy)
        .filter(CourierEarningPolicy.active.is_(True))
        .order_by(CourierEarningPolicy.id.desc())
        .first()
    )
    if policy is None:
        policy = CourierEarningPolicy(
            amount_kobo=COURIER_DEFAULT_EARNING_KOBO,
            currency="NGN",
            active=True,
        )
        db.add(policy)
        db.flush()
    return policy


def create_courier_earning_for_delivery(
    db: Session,
    order: Order,
    current_user: User,
):
    existing = (
        db.query(CourierEarning)
        .filter(CourierEarning.order_id == order.id)
        .first()
    )
    if existing is not None:
        return existing

    policy = get_active_courier_earning_policy(db)
    earning = CourierEarning(
        courier_id=current_user.id,
        order_id=order.id,
        amount_kobo=policy.amount_kobo,
        currency=policy.currency,
        status="available",
    )
    db.add(earning)
    db.flush()
    db.add(
        CourierLedgerEntry(
            courier_id=current_user.id,
            earning_id=earning.id,
            entry_type="earning",
            amount_kobo=earning.amount_kobo,
            currency=earning.currency,
            description=f"Delivery earning for order #{order.id}",
        )
    )
    return earning


def complete_delivery(db: Session, order_id: int, current_user: User):
    order = db.query(Order).filter(
        Order.id == order_id,
        Order.courier_id == current_user.id,
    ).first()
    if order is None:
        return None
    if order.status != "out_for_delivery":
        return "order_not_out_for_delivery"
    if not is_valid_transition(order.status, "delivered"):
        return "invalid_transition"
    from app.deliveries import record_earning
    order.status = "delivered"
    record_earning(db, order, current_user.id, failed=False)
    db.commit()
    db.refresh(order)
    return order


def get_courier_earnings_summary(db: Session, current_user: User):
    total_earned = (
        db.query(func.coalesce(func.sum(CourierEarning.amount_kobo), 0))
        .filter(CourierEarning.courier_id == current_user.id)
        .scalar()
    )
    pending = (
        db.query(func.coalesce(func.sum(CourierEarning.amount_kobo), 0))
        .filter(
            CourierEarning.courier_id == current_user.id,
            CourierEarning.status == "pending",
        )
        .scalar()
    )
    available = (
        db.query(func.coalesce(func.sum(CourierLedgerEntry.amount_kobo), 0))
        .filter(CourierLedgerEntry.courier_id == current_user.id)
        .scalar()
    )
    recent = (
        db.query(CourierEarning, Order)
        .join(Order, Order.id == CourierEarning.order_id)
        .filter(CourierEarning.courier_id == current_user.id)
        .order_by(CourierEarning.created_at.desc(), CourierEarning.id.desc())
        .limit(10)
        .all()
    )
    return {
        "available_balance_kobo": int(available or 0),
        "pending_earnings_kobo": int(pending or 0),
        "total_earned_kobo": int(total_earned or 0),
        "currency": "NGN",
        "recent_earnings": [
            {
                "id": earning.id,
                "order_id": order.id,
                "medicine_name": order.medicine_name,
                "amount_kobo": earning.amount_kobo,
                "currency": earning.currency,
                "status": earning.status,
                "created_at": earning.created_at,
            }
            for earning, order in recent
        ],
    }


def get_courier_earnings_history(db: Session, current_user: User):
    return (
        db.query(CourierEarning, Order)
        .join(Order, Order.id == CourierEarning.order_id)
        .filter(CourierEarning.courier_id == current_user.id)
        .order_by(CourierEarning.created_at.desc(), CourierEarning.id.desc())
        .all()
    )
