"""Payout accounts for pharmacies and couriers (#3 sections 4 and 5).

Responses carry the bank-verified account name and the last four digits only.
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import crud
from app.dependencies import get_db
from app.models import CourierProfile, Pharmacy, PharmacistProfile, User
from app.payouts import service
from app.payouts.provider import PayoutProvider, PayoutProviderError, cached_banks, get_payout_provider
from app.security import require_courier, require_verified_pharmacist, get_current_active_user

router = APIRouter(tags=["Payout Accounts"])


class BankOut(BaseModel):
    code: str
    name: str


class ResolveIn(BaseModel):
    bank_code: str = Field(min_length=1, max_length=20)
    account_number: str = Field(min_length=1, max_length=20)


class ResolveOut(BaseModel):
    account_name: str


class PharmacyAccountIn(ResolveIn):
    account_holder: str = Field(pattern="^(business|personal)$")
    settlement_schedule: str = Field(pattern="^(auto|weekly|monthly)$")


class CourierAccountIn(ResolveIn):
    pass


class PendingChange(BaseModel):
    bank_name: str
    account_name: str
    account_last4: str
    requested_at: object


class AccountOut(BaseModel):
    bank_name: str
    account_name: str
    account_last4: str
    account_holder: str
    settlement_schedule: str | None
    status: str
    pending_change: dict | None = None


def _pharmacy(db: Session, user: User) -> Pharmacy:
    profile = db.query(PharmacistProfile).filter(PharmacistProfile.user_id == user.id).first()
    pharmacy = db.get(Pharmacy, profile.pharmacy_id) if profile else None
    if pharmacy is None:
        raise HTTPException(404, "Pharmacy not found")
    return pharmacy


def require_courier_not_rejected(user: User = Depends(require_courier), db: Session = Depends(get_db)) -> User:
    """Couriers add their account during onboarding, so pending couriers may too."""
    state = crud.get_verification_state(db=db, user=user)
    if state is None or state[0] == "rejected":
        raise HTTPException(403, "Professional verification required")
    return user


def _banks_user(user: User = Depends(get_current_active_user), db: Session = Depends(get_db)) -> User:
    if user.role == "courier":
        return require_courier_not_rejected(user, db)
    if user.role == "pharmacist":
        state = crud.get_verification_state(db=db, user=user)
        if state is not None and state[0] == "verified":
            return user
    raise HTTPException(403, "Insufficient permissions")


@router.get("/payouts/banks", response_model=list[BankOut])
def banks(_: User = Depends(_banks_user), provider: PayoutProvider = Depends(get_payout_provider)):
    try:
        return [{"code": b.code, "name": b.name} for b in cached_banks(provider)]
    except PayoutProviderError:
        raise HTTPException(502, "Bank list is unavailable. Try again shortly.")


# ---------- pharmacist ----------

@router.post("/pharmacist/payout-account/resolve", response_model=ResolveOut)
def pharmacist_resolve(payload: ResolveIn, user: User = Depends(require_verified_pharmacist),
                       provider: PayoutProvider = Depends(get_payout_provider)):
    _, name = service.resolve_name(provider, user, payload.bank_code, payload.account_number)
    return {"account_name": name}


@router.put("/pharmacist/payout-account", response_model=AccountOut)
def pharmacist_save(payload: PharmacyAccountIn, user: User = Depends(require_verified_pharmacist),
                    db: Session = Depends(get_db), provider: PayoutProvider = Depends(get_payout_provider)):
    pharmacy = _pharmacy(db, user)
    return service.save_account(db, provider, actor=user, owner_type="pharmacy", owner_id=pharmacy.id,
                                owner_label=pharmacy.name, bank_code=payload.bank_code,
                                account_number=payload.account_number, account_holder=payload.account_holder,
                                settlement_schedule=payload.settlement_schedule)


@router.get("/pharmacist/payout-account", response_model=AccountOut)
def pharmacist_get(user: User = Depends(require_verified_pharmacist), db: Session = Depends(get_db)):
    pharmacy = _pharmacy(db, user)
    return _current_view(db, "pharmacy", pharmacy.id)


# ---------- courier ----------

@router.post("/courier/payout-account/resolve", response_model=ResolveOut)
def courier_resolve(payload: ResolveIn, user: User = Depends(require_courier_not_rejected),
                    provider: PayoutProvider = Depends(get_payout_provider)):
    _, name = service.resolve_name(provider, user, payload.bank_code, payload.account_number)
    return {"account_name": name}


@router.put("/courier/payout-account", response_model=AccountOut)
def courier_save(payload: CourierAccountIn, user: User = Depends(require_courier_not_rejected),
                 db: Session = Depends(get_db), provider: PayoutProvider = Depends(get_payout_provider)):
    return service.save_account(db, provider, actor=user, owner_type="courier", owner_id=user.id,
                                owner_label=user.full_name, bank_code=payload.bank_code,
                                account_number=payload.account_number, account_holder="personal",
                                settlement_schedule=None)


@router.get("/courier/payout-account", response_model=AccountOut)
def courier_get(user: User = Depends(require_courier_not_rejected), db: Session = Depends(get_db)):
    return _current_view(db, "courier", user.id)


def _current_view(db, owner_type, owner_id):
    active = service.current(db, owner_type, owner_id, "active")
    pending = service.current(db, owner_type, owner_id, "pending_approval")
    if active is not None:
        return service.view(active, pending)
    if pending is not None:
        return service.view(pending)
    raise HTTPException(404, "No payout account yet")
