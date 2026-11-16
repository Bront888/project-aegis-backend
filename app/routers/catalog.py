"""Public, read-only medicine catalog. Only purchasable items are exposed."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.catalog_schemas import (
    MAX_PRICE_KOBO,
    MedicineDetail,
    MedicineListItem,
    MedicineListResponse,
    Offer,
    OfferListResponse,
    PharmacyCatalogItem,
    PharmacyCatalogResponse,
)
from app import config
from app.coverage import pharmacies_serving, pharmacies_serving_town_id
from app.locations import CHAIN_ERROR
from app.payouts.service import payout_ready_pharmacy_ids
from app.dependencies import get_db
from app.ratelimit import public_read_limit
from app.models import Medicine, Pharmacy, PharmacyInventory

router = APIRouter(tags=["Catalog"], dependencies=[Depends(public_read_limit)])


def _town_filter(town: str | None, town_id: int | None):
    """Only pharmacies serving the chosen town. `town_id` (#10) wins; the
    #8 free-text `town` is refused once REQUIRE_TOWN_IDS is on."""
    if town_id is not None:
        return PharmacyInventory.pharmacy_id.in_(pharmacies_serving_town_id(town_id))
    if town is not None:
        if config.REQUIRE_TOWN_IDS:
            raise HTTPException(422, CHAIN_ERROR)
        return PharmacyInventory.pharmacy_id.in_(pharmacies_serving(town))
    return None

MAX_SEARCH_LENGTH = 80


def like_pattern(term: str) -> str:
    """Escape LIKE wildcards so user input is matched literally."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _purchasable():
    filters = (
        Medicine.is_active.is_(True),
        PharmacyInventory.is_available.is_(True),
        PharmacyInventory.stock_quantity > 0,
    )
    if config.REQUIRE_PAYOUT_ACCOUNT:
        # #3 section 4: a pharmacy without an active payout account is hidden.
        filters += (PharmacyInventory.pharmacy_id.in_(payout_ready_pharmacy_ids()),)
    return filters


def _search_filters(search: str | None, category: str | None, requires_prescription: bool | None):
    filters = []
    if search:
        pattern = like_pattern(search.strip())
        filters.append(
            Medicine.name.ilike(pattern, escape="\\")
            | Medicine.generic_name.ilike(pattern, escape="\\")
        )
    if category:
        filters.append(func.lower(Medicine.category) == category.strip().lower())
    if requires_prescription is not None:
        filters.append(Medicine.requires_prescription.is_(requires_prescription))
    return filters


@router.get("/catalog/medicines", response_model=MedicineListResponse)
def list_medicines(
    search: str | None = Query(None, max_length=MAX_SEARCH_LENGTH),
    category: str | None = Query(None, max_length=60),
    requires_prescription: bool | None = None,
    pharmacy_id: int | None = Query(None, ge=1),
    town: str | None = Query(None, max_length=80),
    town_id: int | None = Query(None, ge=1),
    limit: int = Query(20, ge=1, le=50),
    offset: int = Query(0, ge=0, le=10_000),
    db: Session = Depends(get_db),
):
    filters = [*_purchasable(), *_search_filters(search, category, requires_prescription)]
    if pharmacy_id is not None:
        filters.append(PharmacyInventory.pharmacy_id == pharmacy_id)
    town_filter = _town_filter(town, town_id)
    if town_filter is not None:
        filters.append(town_filter)

    grouped = (
        db.query(
            Medicine.id.label("id"),
            func.min(PharmacyInventory.price_kobo).label("from_price"),
            func.count(PharmacyInventory.id).label("pharmacies"),
        )
        .join(PharmacyInventory, PharmacyInventory.medicine_id == Medicine.id)
        .filter(*filters)
        .group_by(Medicine.id)
        .subquery()
    )
    total = db.query(func.count()).select_from(grouped).scalar()
    rows = (
        db.query(Medicine, grouped.c.from_price, grouped.c.pharmacies)
        .join(grouped, grouped.c.id == Medicine.id)
        .order_by(func.lower(Medicine.name), Medicine.id)
        .limit(limit)
        .offset(offset)
        .all()
    )
    return MedicineListResponse(
        total=total,
        items=[
            MedicineListItem(
                id=m.id,
                name=m.name,
                generic_name=m.generic_name,
                category=m.category,
                strength=m.strength,
                dosage_form=m.dosage_form,
                description=m.description,
                requires_prescription=m.requires_prescription,
                from_price_kobo=price,
                pharmacies_available=pharmacies,
            )
            for m, price, pharmacies in rows
        ],
    )


@router.get("/catalog/medicines/{medicine_id}", response_model=MedicineDetail)
def get_medicine(
    medicine_id: int,
    town: str | None = Query(None, max_length=80),
    town_id: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
):
    town_filter = _town_filter(town, town_id)
    medicine = (
        db.query(Medicine)
        .filter(Medicine.id == medicine_id, Medicine.is_active.is_(True))
        .first()
    )
    if medicine is None:
        raise HTTPException(404, "Medicine not found")

    offers = (
        db.query(PharmacyInventory, Pharmacy)
        .join(Pharmacy, Pharmacy.id == PharmacyInventory.pharmacy_id)
        .join(Medicine, Medicine.id == PharmacyInventory.medicine_id)
        .filter(
            PharmacyInventory.medicine_id == medicine.id,
            *_purchasable(),
            *([town_filter] if town_filter is not None else []),
        )
        .order_by(PharmacyInventory.price_kobo, Pharmacy.id)
        .all()
    )
    return MedicineDetail(
        id=medicine.id,
        name=medicine.name,
        generic_name=medicine.generic_name,
        category=medicine.category,
        strength=medicine.strength,
        dosage_form=medicine.dosage_form,
        description=medicine.description,
        requires_prescription=medicine.requires_prescription,
        offers=[
            Offer(
                pharmacy_id=inv.pharmacy_id,
                pharmacy_name=pharmacy.name,
                city=pharmacy.city,
                price_kobo=inv.price_kobo,
                stock_quantity=inv.stock_quantity,
                is_open=pharmacy.is_open,
            )
            for inv, pharmacy in offers
        ],
    )


@router.get("/pharmacies/{pharmacy_id}/catalog", response_model=PharmacyCatalogResponse)
def pharmacy_catalog(
    pharmacy_id: int,
    search: str | None = Query(None, max_length=MAX_SEARCH_LENGTH),
    category: str | None = Query(None, max_length=60),
    limit: int = Query(20, ge=1, le=50),
    offset: int = Query(0, ge=0, le=10_000),
    db: Session = Depends(get_db),
):
    pharmacy = db.query(Pharmacy).filter(Pharmacy.id == pharmacy_id).first()
    if pharmacy is None:
        raise HTTPException(404, "Pharmacy not found")

    filters = [
        PharmacyInventory.pharmacy_id == pharmacy_id,
        *_purchasable(),
        *_search_filters(search, category, None),
    ]
    query = (
        db.query(PharmacyInventory, Medicine)
        .join(Medicine, Medicine.id == PharmacyInventory.medicine_id)
        .filter(*filters)
    )
    total = query.count()
    rows = query.order_by(func.lower(Medicine.name), Medicine.id).limit(limit).offset(offset).all()
    return PharmacyCatalogResponse(
        pharmacy_id=pharmacy.id,
        pharmacy_name=pharmacy.name,
        total=total,
        items=[
            PharmacyCatalogItem(
                medicine_id=m.id,
                name=m.name,
                generic_name=m.generic_name,
                category=m.category,
                strength=m.strength,
                dosage_form=m.dosage_form,
                requires_prescription=m.requires_prescription,
                price_kobo=inv.price_kobo,
                stock_quantity=inv.stock_quantity,
            )
            for inv, m in rows
        ],
    )



LOW_STOCK_AT = 5  # stock_level "low" at or below this; exact counts are not shown


@router.get("/catalog/offers", response_model=OfferListResponse)
def list_offers(
    search: str | None = Query(None, max_length=MAX_SEARCH_LENGTH),
    category: str | None = Query(None, max_length=60),
    town_id: int | None = Query(None, ge=1),
    open_now: bool | None = None,
    requires_prescription: bool | None = None,
    in_stock: bool | None = None,  # every listed offer is in stock; kept for clients that send it
    min_price_kobo: int | None = Query(None, ge=0, le=MAX_PRICE_KOBO),
    max_price_kobo: int | None = Query(None, ge=0, le=MAX_PRICE_KOBO),
    sort: str = Query("price", pattern="^(price|name)$"),
    limit: int = Query(20, ge=1, le=50),
    offset: int = Query(0, ge=0, le=10_000),
    db: Session = Depends(get_db),
):
    """One row per medicine and pharmacy that can be bought today."""
    from app.opening import open_now_filter

    filters = [*_purchasable(), *_search_filters(search, category, requires_prescription)]
    if town_id is not None:
        filters.append(PharmacyInventory.pharmacy_id.in_(pharmacies_serving_town_id(town_id)))
    if open_now is True:
        filters.append(open_now_filter())
    elif open_now is False:
        filters.append(~open_now_filter())
    if min_price_kobo is not None:
        filters.append(PharmacyInventory.price_kobo >= min_price_kobo)
    if max_price_kobo is not None:
        filters.append(PharmacyInventory.price_kobo <= max_price_kobo)

    base = (db.query(PharmacyInventory, Medicine, Pharmacy)
            .join(Medicine, Medicine.id == PharmacyInventory.medicine_id)
            .join(Pharmacy, Pharmacy.id == PharmacyInventory.pharmacy_id)
            .filter(*filters))
    total = base.count()
    order = ((PharmacyInventory.price_kobo, func.lower(Medicine.name)) if sort == "price"
             else (func.lower(Medicine.name), PharmacyInventory.price_kobo))
    rows = base.order_by(*order, PharmacyInventory.id).limit(limit).offset(offset).all()
    return {"total": total, "items": [{
        "medicine_id": m.id, "name": m.name, "generic_name": m.generic_name, "strength": m.strength,
        "dosage_form": m.dosage_form, "pack": m.pack, "requires_prescription": m.requires_prescription,
        "category": m.category, "pharmacy_id": p.id, "pharmacy_name": p.name, "town": p.city,
        "town_id": p.town_id, "price_kobo": inv.price_kobo,
        "stock_level": "low" if inv.stock_quantity <= LOW_STOCK_AT else "in", "is_open": p.is_open,
    } for inv, m, p in rows]}
