from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.models import Pharmacy, PharmacistProfile, User
from app.schemas import PharmacyAdminDetail, PharmacyAdminPharmacist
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
