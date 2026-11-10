"""Admin: payout-account approvals (#3 section 4) and per-pharmacy commission."""

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app import config
from app.audit import log_admin_action
from app.dependencies import get_db
from app.models import PayoutAccount, Pharmacy, User
from app.payouts import service
from app.payouts.provider import PayoutProvider, get_payout_provider
from app.security import require_admin

router = APIRouter(prefix="/admin", tags=["Admin Payouts"])
LAGOS = timezone(timedelta(hours=1))


class RejectIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


def _label(db: Session, acc: PayoutAccount) -> str:
    if acc.owner_type == "pharmacy":
        p = db.get(Pharmacy, acc.pharmacy_id)
        return p.name if p else f"pharmacy {acc.pharmacy_id}"
    u = db.get(User, acc.courier_user_id)
    return u.full_name if u else f"courier {acc.courier_user_id}"


def _admin_view(db: Session, acc: PayoutAccount) -> dict:
    owner_id = acc.pharmacy_id or acc.courier_user_id
    active = service.current(db, acc.owner_type, owner_id, "active")
    return {
        "id": acc.id, "owner_type": acc.owner_type, "pharmacy_id": acc.pharmacy_id,
        "courier_id": acc.courier_user_id, "owner_name": _label(db, acc),
        "bank_name": acc.bank_name, "account_name": acc.account_name, "account_last4": acc.account_last4,
        "account_holder": acc.account_holder, "settlement_schedule": acc.settlement_schedule,
        "status": acc.status, "created_at": acc.created_at, "rejection_reason": acc.rejection_reason,
        "current_account": None if active is None or active.id == acc.id else {
            "bank_name": active.bank_name, "account_name": active.account_name,
            "account_last4": active.account_last4},
    }


@router.get("/payout-accounts")
def list_accounts(
    status: str = Query("pending_approval", pattern="^(pending_approval|active|rejected|superseded)$"),
    owner_type: str | None = Query(None, pattern="^(pharmacy|courier)$"),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    q = db.query(PayoutAccount).filter(PayoutAccount.status == status)
    if owner_type:
        q = q.filter(PayoutAccount.owner_type == owner_type)
    return [_admin_view(db, a) for a in q.order_by(PayoutAccount.created_at, PayoutAccount.id).limit(200).all()]


def _pending(db: Session, account_id: int) -> PayoutAccount:
    acc = db.get(PayoutAccount, account_id)
    if acc is None:
        raise HTTPException(404, "Payout account not found")
    if acc.status != "pending_approval":
        raise HTTPException(409, "This account is not waiting for approval")
    return acc


@router.post("/payout-accounts/{account_id}/approve")
def approve(account_id: int, request: Request, db: Session = Depends(get_db),
            admin: User = Depends(require_admin), provider: PayoutProvider = Depends(get_payout_provider)):
    acc = _pending(db, account_id)
    old = service.current(db, acc.owner_type, acc.pharmacy_id or acc.courier_user_id, "active")
    old_last4 = old.account_last4 if old else None
    service.approve(db, provider, acc, admin, _label(db, acc))
    log_admin_action(db, admin, "payout_account.approve", target_type=acc.owner_type,
                     target_id=acc.pharmacy_id or acc.courier_user_id,
                     summary=f"Payout account changed to ...{acc.account_last4}",
                     details={"old_last4": old_last4, "new_last4": acc.account_last4}, request=request)
    db.commit()
    return _admin_view(db, acc)


@router.post("/payout-accounts/{account_id}/reject")
def reject(account_id: int, payload: RejectIn, request: Request, db: Session = Depends(get_db),
           admin: User = Depends(require_admin)):
    acc = _pending(db, account_id)
    service.reject(db, acc, admin, payload.reason.strip(), _label(db, acc))
    log_admin_action(db, admin, "payout_account.reject", target_type=acc.owner_type,
                     target_id=acc.pharmacy_id or acc.courier_user_id,
                     summary=f"Payout account change to ...{acc.account_last4} rejected",
                     details={"new_last4": acc.account_last4}, request=request)
    db.commit()
    return _admin_view(db, acc)


# ---------- commission (with an optional time-limited launch rate) ----------

class CommissionIn(BaseModel):
    commission_rate_bps: int | None = Field(None, ge=0, le=config.COMMISSION_MAX_BPS)
    launch_commission_bps: int | None = Field(None, ge=0, le=config.COMMISSION_MAX_BPS)
    launch_commission_until: date | None = None

    @model_validator(mode="after")
    def _pair(self):
        if (self.launch_commission_bps is None) != (self.launch_commission_until is None):
            raise ValueError("Send launch_commission_bps and launch_commission_until together")
        return self


def _commission_view(p: Pharmacy) -> dict:
    today = datetime.now(LAGOS).date()
    return {"pharmacy_id": p.id, "commission_rate_bps": p.commission_rate_bps,
            "launch_commission_bps": p.launch_commission_bps,
            "launch_commission_until": p.launch_commission_until,
            "default_bps": config.COMMISSION_DEFAULT_BPS,
            "effective_bps_today": service.effective_commission_bps(p, today)}


@router.get("/pharmacies/{pharmacy_id}/commission")
def get_commission(pharmacy_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    p = db.get(Pharmacy, pharmacy_id)
    if p is None:
        raise HTTPException(404, "Pharmacy not found")
    return _commission_view(p)


@router.put("/pharmacies/{pharmacy_id}/commission")
def put_commission(pharmacy_id: int, payload: CommissionIn, request: Request,
                   db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """Applies to orders checked out from now on; existing orders keep their frozen rate."""
    p = db.get(Pharmacy, pharmacy_id)
    if p is None:
        raise HTTPException(404, "Pharmacy not found")
    before = _commission_view(p)
    p.commission_rate_bps = payload.commission_rate_bps
    p.launch_commission_bps = payload.launch_commission_bps
    p.launch_commission_until = payload.launch_commission_until
    db.flush()
    after = _commission_view(p)
    log_admin_action(db, admin, "pharmacy.commission.update", target_type="pharmacy", target_id=p.id,
                     summary="Commission changed",
                     details={k: (str(before[k]), str(after[k])) for k in
                              ("commission_rate_bps", "launch_commission_bps", "launch_commission_until")},
                     request=request)
    db.commit()
    return after
