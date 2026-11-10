from fastapi import APIRouter, HTTPException, Depends, Query
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.models import Pharmacy, PharmacyServiceArea, User
from app.towns import clean_display_name, normalize_town
from app.schemas import PharmacyCreate, PharmacyResponse
from app.security import require_admin
from app import config
from app.locations import CHAIN_ERROR, picked_location, set_location


router = APIRouter()

@router.post("/pharmacies",
             response_model=PharmacyResponse,
             status_code=201,
)
def create_pharmacy(
    pharmacy_data: PharmacyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    chain = picked_location(db, pharmacy_data, required=config.REQUIRE_TOWN_IDS)
    if chain is None and not pharmacy_data.city:
        raise HTTPException(status_code=422, detail=CHAIN_ERROR)
    city = chain[2].name if chain else pharmacy_data.city
    pharmacy = Pharmacy(name=pharmacy_data.name, city=city, street_address=pharmacy_data.street_address)
    if chain:
        set_location(pharmacy, chain)

    db.add(pharmacy)
    db.flush()
    # A new pharmacy starts by serving its own town.
    # Admins change this with PUT /admin/pharmacies/{id}/service-areas.
    if chain:
        town = chain[2]
        db.add(PharmacyServiceArea(pharmacy_id=pharmacy.id, town=town.normalised_name,
                                   display_name=town.name, town_id=town.id))
    else:
        town = clean_display_name(city)
        if town is not None:
            db.add(PharmacyServiceArea(pharmacy_id=pharmacy.id, town=normalize_town(town), display_name=town))
    db.commit()
    db.refresh(pharmacy)

    return pharmacy


@router.get("/pharmacies", response_model=list[PharmacyResponse])
def pharmacies(town_id: int | None = Query(None, ge=1), db: Session = Depends(get_db)):
    # response_model keeps internal columns (commission rate) out of this public list.
    q = db.query(Pharmacy)
    if town_id is not None:
        q = q.filter(Pharmacy.town_id == town_id)
    return q.order_by(Pharmacy.name).all()


@router.get("/pharmacies/{pharmacy_id}", response_model=PharmacyResponse)
def pharmacy(
    pharmacy_id: int,
    db: Session = Depends(get_db),
):
    pharmacy = (
        db.query(Pharmacy)
        .filter(Pharmacy.id == pharmacy_id)
        .first()
    )

    if pharmacy is None:
        raise HTTPException(
            status_code=404,
            detail="Pharmacy not found",
        )

    return pharmacy


@router.get("/search", response_model=list[PharmacyResponse])
def search_pharmacies(
    city: str = Query(..., max_length=80),
    db: Session = Depends(get_db),
):
    # Old screens only; removed at launch (#10). Wildcards are matched literally.
    needle = city.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return (
        db.query(Pharmacy)
        .filter(Pharmacy.city.ilike(needle, escape="\\"))
        .all()
    )
