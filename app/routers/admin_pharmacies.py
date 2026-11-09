from fastapi import APIRouter, Depends, HTTPException, Request

from app.audit import log_admin_action
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.models import Pharmacy, PharmacistProfile, PharmacyServiceArea, User
from app.towns import MAX_TOWNS_PER_PHARMACY, clean_display_name, normalize_town
from pydantic import BaseModel, Field
from app.schemas import PharmacyAdminDetail, PharmacyAdminPharmacist, PharmacyResponse, PharmacyUpdate
from app.security import require_admin


router = APIRouter(prefix="/admin/pharmacies", tags=["Admin Pharmacies"])


@router.get("/{pharmacy_id}", response_model=PharmacyAdminDetail)
def get_pharmacy_admin_detail(
    pharmacy_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    pharmacy = db.query(Pharmacy).filter(Pharmacy.id == pharmacy_id).first()

    if pharmacy is None:
        raise HTTPException(status_code=404, detail="Pharmacy not found")

    pharmacists = (
        db.query(User, PharmacistProfile)
        .join(PharmacistProfile, PharmacistProfile.user_id == User.id)
        .filter(
            User.role == "pharmacist",
            PharmacistProfile.pharmacy_id == pharmacy_id,
        )
        .order_by(User.full_name.asc())
        .all()
    )

    return PharmacyAdminDetail(
        id=pharmacy.id,
        name=pharmacy.name,
        city=pharmacy.city,
        pharmacists=[
            PharmacyAdminPharmacist(
                user_id=user.id,
                full_name=user.full_name,
                email=user.email,
                phone_number=user.phone_number,
                professional_position=profile.professional_position,
                verification_status=profile.verification_status,
            )
            for user, profile in pharmacists
        ],
    )


@router.put("/{pharmacy_id}", response_model=PharmacyResponse)
def update_pharmacy(
    pharmacy_id: int,
    pharmacy_data: PharmacyUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    pharmacy = db.query(Pharmacy).filter(Pharmacy.id == pharmacy_id).first()

    if pharmacy is None:
        raise HTTPException(status_code=404, detail="Pharmacy not found")

    before = {"name": pharmacy.name, "city": pharmacy.city}
    pharmacy.name = pharmacy_data.name
    pharmacy.city = pharmacy_data.city
    log_admin_action(
        db, current_user, "pharmacy.update", target_type="pharmacy", target_id=pharmacy.id,
        summary="Pharmacy details changed",
        details={"old_name": before["name"], "new_name": pharmacy.name,
                 "old_city": before["city"], "new_city": pharmacy.city},
        request=request,
    )
    db.commit()
    db.refresh(pharmacy)

    return pharmacy


class ServiceAreas(BaseModel):
    towns: list[str]


class ServiceAreasUpdate(BaseModel):
    towns: list[str] = Field(max_length=MAX_TOWNS_PER_PHARMACY)


def _areas(db: Session, pharmacy_id: int) -> list[str]:
    rows = (db.query(PharmacyServiceArea).filter(PharmacyServiceArea.pharmacy_id == pharmacy_id)
            .order_by(PharmacyServiceArea.town).all())
    return [r.display_name for r in rows]


@router.get("/{pharmacy_id}/service-areas", response_model=ServiceAreas)
def get_service_areas(
    pharmacy_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    if db.get(Pharmacy, pharmacy_id) is None:
        raise HTTPException(status_code=404, detail="Pharmacy not found")
    return ServiceAreas(towns=_areas(db, pharmacy_id))


@router.put("/{pharmacy_id}/service-areas", response_model=ServiceAreas)
def put_service_areas(
    pharmacy_id: int,
    payload: ServiceAreasUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Replace the towns a pharmacy serves. Existing orders keep their frozen town."""
    if db.get(Pharmacy, pharmacy_id) is None:
        raise HTTPException(status_code=404, detail="Pharmacy not found")
    wanted: dict[str, str] = {}
    for position, raw in enumerate(payload.towns, start=1):
        display = clean_display_name(raw) if isinstance(raw, str) else None
        if display is None:
            # Fixed text with the position only; the input is never echoed.
            raise HTTPException(
                status_code=422,
                detail=f"Town {position}: use 2 to 80 letters, digits, spaces or - . '",
            )
        wanted.setdefault(normalize_town(display), display)

    old = _areas(db, pharmacy_id)
    db.query(PharmacyServiceArea).filter(PharmacyServiceArea.pharmacy_id == pharmacy_id).delete()
    for town, display in wanted.items():
        db.add(PharmacyServiceArea(pharmacy_id=pharmacy_id, town=town, display_name=display))
    db.flush()
    new = _areas(db, pharmacy_id)
    log_admin_action(db, current_user, "pharmacy.service_areas.update", target_type="pharmacy",
                     target_id=pharmacy_id, summary=f"Towns served: {len(old)} -> {len(new)}",
                     details={"old_towns": old, "new_towns": new}, request=request)
    db.commit()
    return ServiceAreas(towns=new)
