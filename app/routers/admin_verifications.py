from fastapi import APIRouter, Depends, HTTPException, Request
from app.audit import log_admin_action
from app.contracts import contract_status, ensure_signed_before_approval
from app.locations import location_of
from app.models import Pharmacy, PharmacyServiceArea, Town
from sqlalchemy.orm import Session

from app import crud
from app.dependencies import get_db
from app.models import User
from app.schemas import (
    AdminCourierOperationsDetail,
    AdminCourierOperationalOrder,
    AdminCourierSummary,
    CourierVerificationDetail,
    CourierVerificationSummary,
    PharmacistVerificationDetail,
    PharmacistVerificationSummary,
    ProfessionalVerificationAuditResponse,
    ProfessionalVerificationReject,
)
from app.security import require_admin

router = APIRouter(prefix="/admin/verifications", tags=["Admin Verification"])


def _pharmacist_summary(db, user: User, profile):
    return PharmacistVerificationSummary(
        user_id=user.id,
        full_name=user.full_name,
        email=user.email,
        phone_number=user.phone_number,
        profile_picture=user.profile_picture,
        pharmacy_id=profile.pharmacy_id,
        professional_position=profile.professional_position,
        verification_status=profile.verification_status,
        contract=contract_status(db, user),
        location=location_of(db, user),
    )


def _pharmacist_detail(db, user: User, profile):
    return PharmacistVerificationDetail(
        user_id=user.id,
        full_name=user.full_name,
        email=user.email,
        phone_number=user.phone_number,
        profile_picture=user.profile_picture,
        pharmacy_id=profile.pharmacy_id,
        professional_position=profile.professional_position,
        verification_status=profile.verification_status,
        contract=contract_status(db, user),
        location=location_of(db, user),
        date_of_birth=user.date_of_birth,
        residential_address=user.residential_address,
        pcn_number=profile.pcn_number,
        license_number=profile.license_number,
        license_expiry_date=profile.license_expiry_date,
        professional_document=profile.professional_document,
        government_id_type=profile.government_id_type,
        government_id_number=profile.government_id_number,
        government_id_document=profile.government_id_document,
        emergency_contact_name=profile.emergency_contact_name,
        emergency_contact_relationship=profile.emergency_contact_relationship,
        emergency_contact_phone=profile.emergency_contact_phone,
    )


def _courier_summary(db, user: User, profile):
    return CourierVerificationSummary(
        user_id=user.id,
        full_name=user.full_name,
        email=user.email,
        phone_number=user.phone_number,
        profile_picture=user.profile_picture,
        vehicle_type=profile.vehicle_type,
        delivery_coverage_area=profile.delivery_coverage_area,
        verification_status=profile.verification_status,
        contract=contract_status(db, user),
        location=location_of(db, user),
    )


def _courier_detail(db, user: User, profile):
    return CourierVerificationDetail(
        user_id=user.id,
        full_name=user.full_name,
        email=user.email,
        phone_number=user.phone_number,
        profile_picture=user.profile_picture,
        vehicle_type=profile.vehicle_type,
        delivery_coverage_area=profile.delivery_coverage_area,
        verification_status=profile.verification_status,
        contract=contract_status(db, user),
        location=location_of(db, user),
        date_of_birth=user.date_of_birth,
        residential_address=user.residential_address,
        government_id_type=profile.government_id_type,
        government_id_number=profile.government_id_number,
        government_id_document=profile.government_id_document,
        profile_document=profile.profile_document,
        vehicle_registration_number=profile.vehicle_registration_number,
        driver_license_number=profile.driver_license_number,
        driver_license_expiry_date=profile.driver_license_expiry_date,
        driver_license_document=profile.driver_license_document,
        emergency_contact_name=profile.emergency_contact_name,
        emergency_contact_relationship=profile.emergency_contact_relationship,
        emergency_contact_phone=profile.emergency_contact_phone,
    )


@router.get("/pharmacists", response_model=list[PharmacistVerificationSummary])
def list_pending_pharmacists(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    return [_pharmacist_summary(db, user, profile) for user, profile in crud.get_pending_pharmacists(db)]


@router.get("/pharmacists/{user_id}", response_model=PharmacistVerificationDetail)
def get_pharmacist_application(
    user_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    result = crud.get_pharmacist_verification(db, user_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Pharmacist application not found")
    user, profile = result
    return _pharmacist_detail(db, user, profile)


@router.post("/pharmacists/{user_id}/approve", response_model=PharmacistVerificationDetail)
def approve_pharmacist(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    existing = crud.get_pharmacist_verification(db, user_id)
    if existing is not None:
        ensure_signed_before_approval(db, existing[0])
    result = crud.decide_professional_verification(db, user_id, "pharmacist", "verified", admin.id)
    if result is None:
        raise HTTPException(status_code=404, detail="Pharmacist application not found")
    if result == "invalid_transition":
        raise HTTPException(status_code=409, detail="Pharmacist verification is no longer pending")
    user, profile = result
    log_admin_action(db, admin, "verification.approve", target_type="pharmacist", target_id=user_id,
                     summary="Pharmacist application approved",
                     details={"decision": "verified"}, request=request)
    _first_service_area_on_approval(db, admin, user, profile, request)
    db.commit()
    return _pharmacist_detail(db, user, profile)


def _first_service_area_on_approval(db, admin, user, profile, request) -> None:
    """#10: the pharmacy's own town becomes its first service area when an
    admin approves its pharmacist. Pharmacists never add areas themselves."""
    pharmacy = db.get(Pharmacy, profile.pharmacy_id)
    if pharmacy is None:
        return
    if pharmacy.town_id is None and user.town_id is not None:
        # The applicant's stated pharmacy town, reviewed by the approving admin.
        pharmacy.state_id, pharmacy.lga_id, pharmacy.town_id = user.state_id, user.lga_id, user.town_id
    if pharmacy.town_id is None:
        return
    town = db.get(Town, pharmacy.town_id)
    if town is None or not town.active:
        return
    has_any = db.query(PharmacyServiceArea).filter(PharmacyServiceArea.pharmacy_id == pharmacy.id,
                                                    PharmacyServiceArea.town_id.isnot(None)).first()
    same_name = db.query(PharmacyServiceArea).filter(PharmacyServiceArea.pharmacy_id == pharmacy.id,
                                                      PharmacyServiceArea.town == town.normalised_name).first()
    if has_any is not None:
        return
    if same_name is not None:
        same_name.town_id, same_name.display_name = town.id, town.name  # link the #8 text row
    else:
        db.add(PharmacyServiceArea(pharmacy_id=pharmacy.id, town=town.normalised_name,
                                   display_name=town.name, town_id=town.id))
    log_admin_action(db, admin, "pharmacy.service_areas.update", target_type="pharmacy",
                     target_id=pharmacy.id, summary="First town added on pharmacist approval",
                     details={"old_towns": [], "new_towns": [f"{town.name} (#{town.id})"]}, request=request)


@router.post("/pharmacists/{user_id}/reject", response_model=PharmacistVerificationDetail)
def reject_pharmacist(
    user_id: int,
    rejection: ProfessionalVerificationReject,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    result = crud.decide_professional_verification(db, user_id, "pharmacist", "rejected", admin.id, rejection.rejection_reason)
    if result is None:
        raise HTTPException(status_code=404, detail="Pharmacist application not found")
    if result == "invalid_transition":
        raise HTTPException(status_code=409, detail="Pharmacist verification is no longer pending")
    user, profile = result
    log_admin_action(db, admin, "verification.reject", target_type="pharmacist", target_id=user_id,
                     summary="Pharmacist application rejected",
                     details={"decision": "rejected", "reason": rejection.rejection_reason}, request=request)
    db.commit()
    return _pharmacist_detail(db, user, profile)


@router.get("/pharmacists/{user_id}/history", response_model=list[ProfessionalVerificationAuditResponse])
def pharmacist_verification_history(
    user_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    if crud.get_pharmacist_verification(db, user_id) is None:
        raise HTTPException(status_code=404, detail="Pharmacist application not found")
    return crud.get_professional_verification_history(db, user_id, "pharmacist")


@router.get("/courier-directory", response_model=list[AdminCourierSummary])
def list_admin_couriers(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    return [
        AdminCourierSummary(
            user_id=user.id,
            full_name=user.full_name,
            email=user.email,
            phone_number=user.phone_number,
            vehicle_type=profile.vehicle_type,
            delivery_coverage_area=profile.delivery_coverage_area,
            verification_status=profile.verification_status,
            active_order_count=active_order_count,
        )
        for user, profile, active_order_count in crud.get_admin_couriers(db)
    ]


@router.get("/couriers", response_model=list[CourierVerificationSummary])
def list_pending_couriers(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    return [_courier_summary(db, user, profile) for user, profile in crud.get_pending_couriers(db)]


@router.get("/couriers/{user_id}", response_model=CourierVerificationDetail)
def get_courier_application(
    user_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    result = crud.get_courier_verification(db, user_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Courier application not found")
    user, profile = result
    return _courier_detail(db, user, profile)


@router.get(
    "/couriers/{user_id}/operations",
    response_model=AdminCourierOperationsDetail,
)
def get_courier_operations(
    user_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    result = crud.get_admin_courier_operations(db, user_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Courier application not found")

    user, profile, active_orders, history = result
    return AdminCourierOperationsDetail(
        **_courier_detail(db, user, profile).model_dump(),
        active_order_count=len(active_orders),
        active_orders=[
            AdminCourierOperationalOrder(
                id=order.id,
                patient_id=patient.id,
                patient_name=patient.full_name,
                pharmacy_id=pharmacy.id,
                pharmacy_name=pharmacy.name,
                medicine_name=order.medicine_name,
                quantity=order.quantity,
                status=order.status,
            )
            for order, patient, pharmacy in active_orders
        ],
        verification_history=[
            ProfessionalVerificationAuditResponse.model_validate(entry)
            for entry in history
        ],
    )


@router.post("/couriers/{user_id}/approve", response_model=CourierVerificationDetail)
def approve_courier(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    existing = crud.get_courier_verification(db, user_id)
    if existing is not None:
        ensure_signed_before_approval(db, existing[0])
    result = crud.decide_professional_verification(db, user_id, "courier", "verified", admin.id)
    if result is None:
        raise HTTPException(status_code=404, detail="Courier application not found")
    if result == "invalid_transition":
        raise HTTPException(status_code=409, detail="Courier verification is no longer pending")
    user, profile = result
    log_admin_action(db, admin, "verification.approve", target_type="courier", target_id=user_id,
                     summary="Courier application approved",
                     details={"decision": "verified"}, request=request)
    db.commit()
    return _courier_detail(db, user, profile)


@router.post("/couriers/{user_id}/reject", response_model=CourierVerificationDetail)
def reject_courier(
    user_id: int,
    rejection: ProfessionalVerificationReject,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    result = crud.decide_professional_verification(db, user_id, "courier", "rejected", admin.id, rejection.rejection_reason)
    if result is None:
        raise HTTPException(status_code=404, detail="Courier application not found")
    if result == "invalid_transition":
        raise HTTPException(status_code=409, detail="Courier verification is no longer pending")
    user, profile = result
    log_admin_action(db, admin, "verification.reject", target_type="courier", target_id=user_id,
                     summary="Courier application rejected",
                     details={"decision": "rejected", "reason": rejection.rejection_reason}, request=request)
    db.commit()
    return _courier_detail(db, user, profile)


@router.get("/couriers/{user_id}/history", response_model=list[ProfessionalVerificationAuditResponse])
def courier_verification_history(
    user_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    if crud.get_courier_verification(db, user_id) is None:
        raise HTTPException(status_code=404, detail="Courier application not found")
    return crud.get_professional_verification_history(db, user_id, "courier")