from datetime import datetime, timedelta, timezone

from app.prelaunch import admin_only_refusal
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app import config, contracts, crud, twofa
from app.locations import location_of, picked_location, set_location
from app.audit import log_admin_action
from app.models import AdminAuditLog, User
from app.schemas import (
    UserCreate,
    UserResponse,
    UserUpdate,
    UserLogin,
    LoginResponse,
    Token,
    PharmacistCreate,
    CourierCreate,
    CourierProfileResponse,
)
from app.security import (
    create_access_token,
    create_refresh_token,
    password_version,
    get_current_active_user,
    require_patient,
    require_courier,
)


router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=UserResponse)
def get_profile(
    current_user=Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    user = crud.get_user_profile(db=db, current_user=current_user)
    response = UserResponse.model_validate(user)
    status_info = crud.get_verification_state(db=db, user=user)
    if status_info is not None:
        response.verification_status, response.rejection_reason = status_info
        response.contract_signed = contracts.has_signed_active(db, user)
    response.location = location_of(db, user)
    return response


def _own_view(db: Session, user) -> UserResponse:
    out = UserResponse.model_validate(user)
    out.location = location_of(db, user)
    return out


def _save_location(db: Session, user, chain) -> None:
    if chain is not None:
        set_location(user, chain)
        db.commit()
        db.refresh(user)


@router.get("/me/courier-profile", response_model=CourierProfileResponse)
def get_courier_profile(
    current_user=Depends(require_courier),
    db: Session = Depends(get_db),
):
    profile = crud.get_courier_profile(db=db, current_user=current_user)
    if profile is None:
        raise HTTPException(status_code=404, detail="Courier profile not found")

    user, courier_profile = profile
    return CourierProfileResponse(
        user_id=user.id,
        full_name=user.full_name,
        email=user.email,
        phone_number=user.phone_number,
        date_of_birth=user.date_of_birth,
        residential_address=user.residential_address,
        profile_picture=user.profile_picture,
        government_id_type=courier_profile.government_id_type,
        vehicle_type=courier_profile.vehicle_type,
        vehicle_registration_number=courier_profile.vehicle_registration_number,
        driver_license_number=courier_profile.driver_license_number,
        driver_license_expiry_date=courier_profile.driver_license_expiry_date,
        delivery_coverage_area=courier_profile.delivery_coverage_area,
        emergency_contact_name=courier_profile.emergency_contact_name,
        emergency_contact_relationship=courier_profile.emergency_contact_relationship,
        emergency_contact_phone=courier_profile.emergency_contact_phone,
        verification_status=courier_profile.verification_status,
    )


@router.patch("/me", response_model=UserResponse)
def update_profile(
    profile_data: UserUpdate,
    current_user=Depends(require_patient),
    db: Session = Depends(get_db),
):
    chain = picked_location(db, profile_data, required=False)
    user = crud.update_user_profile(
        db=db,
        profile_data=profile_data,
        current_user=current_user,
    )
    if user == "phone_exists":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Phone number already registered",
        )
    _save_location(db, user, chain)
    return _own_view(db, user)


@router.post("/register", response_model=UserResponse)
def register_user(user_data: UserCreate, db: Session = Depends(get_db)):
    chain = picked_location(db, user_data, required=config.REQUIRE_TOWN_IDS)
    user = crud.create_user(db=db, user_data=user_data)
    if user is None:
        raise HTTPException(status_code=409, detail="Email already registered")
    _save_location(db, user, chain)
    return _own_view(db, user)


@router.post("/register/pharmacist", response_model=UserResponse, status_code=201)
def register_pharmacist(
    pharmacist_data: PharmacistCreate,
    db: Session = Depends(get_db),
):
    chain = picked_location(db, pharmacist_data, required=config.REQUIRE_TOWN_IDS)
    user = crud.create_pharmacist(
        db=db,
        pharmacist_data=pharmacist_data,
    )

    if user == "pharmacy_not_found":
        raise HTTPException(
            status_code=404,
            detail="Pharmacy not found",
        )

    if user == "user_or_profile_exists":
        raise HTTPException(
            status_code=409,
            detail="User or professional credentials already registered",
        )

    _save_location(db, user, chain)
    return _own_view(db, user)


@router.post("/register/courier", response_model=UserResponse, status_code=201)
def register_courier(
    courier_data: CourierCreate,
    db: Session = Depends(get_db),
):
    chain = picked_location(db, courier_data, required=config.REQUIRE_TOWN_IDS)
    user = crud.create_courier(
        db=db,
        courier_data=courier_data,
    )

    if user == "user_or_profile_exists":
        raise HTTPException(
            status_code=409,
            detail="User or professional credentials already registered",
        )

    _save_location(db, user, chain)
    return _own_view(db, user)


def _user_fields(user) -> dict:
    return dict(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        phone_number=user.phone_number,
        role=user.role,
        date_of_birth=user.date_of_birth,
        residential_address=user.residential_address,
        profile_picture=user.profile_picture,
    )


def _record_failed_admin_login(db: Session, login_data: UserLogin, request: Request) -> None:
    """Audit failed password attempts against admin accounts (capped so an
    attacker cannot flood the log)."""
    admin = db.query(User).filter(User.email == login_data.email, User.role == "admin").first()
    if admin is None:
        return
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=10)
    recent = (
        db.query(AdminAuditLog)
        .filter(AdminAuditLog.admin_id == admin.id,
                AdminAuditLog.action == "admin.login.failed",
                AdminAuditLog.created_at >= since)
        .count()
    )
    if recent < 20:
        log_admin_action(db, admin, "admin.login.failed", target_type="admin", target_id=admin.id,
                         summary="Wrong password", request=request)
        db.commit()


@router.post("/login", response_model=LoginResponse)
def login_user(
    login_data: UserLogin,
    request: Request,
    db: Session = Depends(get_db),
):
    user = crud.authenticate_user(db=db, login_data=login_data)
    if user is not None and admin_only_refusal(user.role):
        user = None  # pre-launch: same answer as a wrong password

    if user is None:
        _record_failed_admin_login(db, login_data, request)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if user.role == "admin":
        # The password alone never yields admin tokens.
        if twofa.is_enrolled(db, user):
            return LoginResponse(
                **_user_fields(user),
                requires_2fa=True,
                challenge_token=twofa.make_challenge(user),
                expires_in=config.ADMIN_2FA_CHALLENGE_SECONDS,
            )
        if config.ADMIN_2FA_REQUIRED:
            return LoginResponse(
                **_user_fields(user),
                access_token=twofa.setup_token(user),
                token_type="bearer",
                mfa_setup_required=True,
            )
        log_admin_action(db, user, "admin.login.success", target_type="admin",
                         target_id=user.id, summary="Signed in", request=request)
        db.commit()

    access_token = create_access_token(
        data={
            "sub": user.email,
            "role": user.role,
        }
    )

    return LoginResponse(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        phone_number=user.phone_number,
        role=user.role,
        date_of_birth=user.date_of_birth,
        residential_address=user.residential_address,
        profile_picture=user.profile_picture,
        access_token=access_token,
        token_type="bearer",
        refresh_token=create_refresh_token(
            data={
                "sub": user.email,
                "role": user.role,
                "pv": password_version(user),
            }
        ),
    )


@router.post("/token", response_model=Token)
def token(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    login_data = UserLogin(email=form_data.username, password=form_data.password)
    user = crud.authenticate_user(db=db, login_data=login_data)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if user.role == "admin" and (config.ADMIN_2FA_REQUIRED or twofa.is_enrolled(db, user)):
        # Form login has no second step; admins must use POST /users/login.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Two-step sign-in required",
        )

    access_token = create_access_token(
        data={
            "sub": user.email,
            "role": user.role,
        }
    )
    return {"access_token": access_token, "token_type": "bearer"}
