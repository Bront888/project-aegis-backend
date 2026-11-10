from fastapi import APIRouter, Depends, HTTPException, Request

from app.audit import log_admin_action
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.models import Pharmacy, PharmacistProfile, PharmacyServiceArea, User
from app.towns import MAX_TOWNS_PER_PHARMACY, clean_display_name, normalize_town
from pydantic import BaseModel, Field
from app.schemas import PharmacyAdminDetail, PharmacyAdminPharmacist, PharmacyResponse, PharmacyUpdate
from app.security import require_admin
from app import config
from app.locations import CHAIN_ERROR, location_of, picked_location, set_location, town_view
from app.models import Town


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

    chain = picked_location(db, pharmacy_data, required=config.REQUIRE_TOWN_IDS)
    if chain is None and not pharmacy_data.city:
        raise HTTPException(status_code=422, detail=CHAIN_ERROR)
    before = {"name": pharmacy.name, "city": pharmacy.city, "town_id": pharmacy.town_id}
    pharmacy.name = pharmacy_data.name
    if chain:
        set_location(pharmacy, chain)
        pharmacy.city = chain[2].name
    else:
        pharmacy.city = pharmacy_data.city
    if pharmacy_data.street_address is not None:
        pharmacy.street_address = pharmacy_data.street_address
    # Changing the pharmacy's own town does not change its service areas or orders.
    log_admin_action(
        db, current_user, "pharmacy.update", target_type="pharmacy", target_id=pharmacy.id,
        summary="Pharmacy details changed",
        details={"old_name": before["name"], "new_name": pharmacy.name,
                 "old_city": before["city"], "new_city": pharmacy.city,
                 "old_town_id": before["town_id"], "new_town_id": pharmacy.town_id},
        request=request,
    )
    db.commit()
    db.refresh(pharmacy)

    return pharmacy


class ServiceArea(BaseModel):
    id: int | None  # None: a #8 free-text town not yet linked to the list
    name: str
    lga: dict | None
    state: dict | None


class ServiceAreas(BaseModel):
    towns: list[ServiceArea]


class ServiceAreasUpdate(BaseModel):
    town_ids: list[int] | None = Field(None, max_length=MAX_TOWNS_PER_PHARMACY)
    # Legacy #8 free text; refused once REQUIRE_TOWN_IDS is on.
    towns: list[str] | None = Field(None, max_length=MAX_TOWNS_PER_PHARMACY)


def _areas(db: Session, pharmacy_id: int) -> list[dict]:
    rows = (db.query(PharmacyServiceArea).filter(PharmacyServiceArea.pharmacy_id == pharmacy_id)
            .order_by(PharmacyServiceArea.town).all())
    out = []
    for r in rows:
        town = db.get(Town, r.town_id) if r.town_id else None
        if town is not None:
            v = town_view(db, town)
            out.append({"id": town.id, "name": town.name, "lga": v["lga"], "state": v["state"]})
        else:
            out.append({"id": None, "name": r.display_name, "lga": None, "state": None})
    return out


def _names(areas: list[dict]) -> list[str]:
    return [a["name"] if a["id"] is None else f'{a["name"]} (#{a["id"]})' for a in areas]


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
    if (payload.town_ids is None) == (payload.towns is None):
        raise HTTPException(status_code=422, detail="Send town_ids")
    rows: dict = {}
    if payload.town_ids is not None:
        names: dict[str, int] = {}
        for position, town_id in enumerate(payload.town_ids, start=1):
            town = db.get(Town, town_id) if town_id > 0 else None
            if town is None or not town.active:
                raise HTTPException(status_code=422, detail=f"Town {position}: {CHAIN_ERROR}")
            if names.get(town.normalised_name, town.id) != town.id:
                raise HTTPException(status_code=422,
                                    detail=f"Town {position}: two towns with the same name cannot both be served")
            names[town.normalised_name] = town.id
            rows.setdefault(town.id, PharmacyServiceArea(
                pharmacy_id=pharmacy_id, town=town.normalised_name, display_name=town.name, town_id=town.id))
    else:
        if config.REQUIRE_TOWN_IDS:
            raise HTTPException(status_code=422, detail=CHAIN_ERROR)
        for position, raw in enumerate(payload.towns, start=1):
            display = clean_display_name(raw) if isinstance(raw, str) else None
            if display is None:
                # Fixed text with the position only; the input is never echoed.
                raise HTTPException(
                    status_code=422,
                    detail=f"Town {position}: use 2 to 80 letters, digits, spaces or - . '",
                )
            rows.setdefault(normalize_town(display), PharmacyServiceArea(
                pharmacy_id=pharmacy_id, town=normalize_town(display), display_name=display))

    old = _areas(db, pharmacy_id)
    db.query(PharmacyServiceArea).filter(PharmacyServiceArea.pharmacy_id == pharmacy_id).delete()
    db.flush()
    for row in rows.values():
        db.add(row)
    db.flush()
    new = _areas(db, pharmacy_id)
    log_admin_action(db, current_user, "pharmacy.service_areas.update", target_type="pharmacy",
                     target_id=pharmacy_id, summary=f"Towns served: {len(old)} -> {len(new)}",
                     details={"old_towns": _names(old), "new_towns": _names(new)}, request=request)
    db.commit()
    return ServiceAreas(towns=new)
