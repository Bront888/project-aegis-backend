"""Payout-account rules (#3 section 4, and the courier account of section 5).

- The account name always comes from the bank lookup, never the client.
- Only the last four digits are ever returned or logged.
- First account: active at once. Any later change: pending_approval; money
  keeps going to the current account until an admin approves.
- The owner is emailed on every change; every change is written to the
  append-only history.
"""

import hashlib
import hmac
import logging
import re
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config
from app.email_service import send_email
from app.models import Pharmacy, PayoutAccount, PayoutAccountEvent, User
from app.payouts.provider import AccountNotFound, PayoutProvider, PayoutProviderError, cached_banks
from app.totp import decrypt_secret, encrypt_secret

log = logging.getLogger("osbront.payouts")
NUBAN = re.compile(r"^\d{10}$")
SCHEDULES = ("auto", "weekly", "monthly")
HOLDERS = ("business", "personal")

_resolves: dict[int, deque] = defaultdict(deque)


def throttle_resolve(user_id: int) -> None:
    """Per-user limit on bank name lookups so they cannot be used to look up strangers."""
    now = time.monotonic()
    hits = _resolves[user_id]
    while hits and now - hits[0] > 3600:
        hits.popleft()
    if len(hits) >= config.PAYOUT_RESOLVE_PER_HOUR:
        raise HTTPException(429, "Too many account lookups. Try again later.")
    hits.append(now)


def reset_throttle() -> None:
    _resolves.clear()


def fingerprint(bank_code: str, account_number: str) -> str:
    key = hashlib.sha256(f"payout-fp:{config.SECRET_KEY}".encode()).digest()
    return hmac.new(key, f"{bank_code}:{account_number}".encode(), hashlib.sha256).hexdigest()


def bank_name(provider: PayoutProvider, bank_code: str) -> str:
    try:
        banks = cached_banks(provider)
    except PayoutProviderError:
        log.warning("payout: bank list unavailable")
        raise HTTPException(502, "Bank list is unavailable. Try again shortly.")
    for b in banks:
        if b.code == bank_code:
            return b.name
    raise HTTPException(422, "Choose your bank from the list")


def resolve_name(provider: PayoutProvider, user: User, bank_code: str, account_number: str) -> tuple[str, str]:
    if not NUBAN.match(account_number or ""):
        raise HTTPException(422, "Account number must be 10 digits")
    name_of_bank = bank_name(provider, bank_code)
    throttle_resolve(user.id)
    try:
        return name_of_bank, provider.resolve(bank_code, account_number)
    except AccountNotFound:
        raise HTTPException(404, "We could not find that account at that bank")
    except PayoutProviderError:
        log.warning("payout: account lookup failed")
        raise HTTPException(502, "Account lookup is unavailable. Try again shortly.")


def _owner_filter(owner_type: str, owner_id: int):
    return (PayoutAccount.pharmacy_id == owner_id) if owner_type == "pharmacy" else (PayoutAccount.courier_user_id == owner_id)


def current(db: Session, owner_type: str, owner_id: int, status: str) -> PayoutAccount | None:
    return (db.query(PayoutAccount)
            .filter(PayoutAccount.owner_type == owner_type, _owner_filter(owner_type, owner_id),
                    PayoutAccount.status == status).first())


def view(acc: PayoutAccount, pending: PayoutAccount | None = None) -> dict:
    out = {"id": acc.id, "bank_name": acc.bank_name, "account_name": acc.account_name,
           "account_last4": acc.account_last4, "account_holder": acc.account_holder,
           "settlement_schedule": acc.settlement_schedule, "status": acc.status}
    out["pending_change"] = None if pending is None else {
        "bank_name": pending.bank_name, "account_name": pending.account_name,
        "account_last4": pending.account_last4, "requested_at": pending.created_at}
    return out


def _event(db, acc, actor: User, action: str, old_last4, new_last4):
    db.add(PayoutAccountEvent(payout_account_id=acc.id, actor_id=actor.id, actor_role=actor.role,
                              action=action, old_last4=old_last4, new_last4=new_last4))


def _alert_owner(subject: str, lines: list[str]) -> None:
    if not config.OWNER_ALERT_EMAIL:
        log.warning("payout: OWNER_ALERT_EMAIL not set; change alert not sent")
        return
    send_email(config.OWNER_ALERT_EMAIL, subject, "\n".join(lines))


def effective_commission_bps(pharmacy: Pharmacy, today) -> int:
    if (pharmacy.launch_commission_bps is not None and pharmacy.launch_commission_until is not None
            and today <= pharmacy.launch_commission_until):
        return pharmacy.launch_commission_bps
    if pharmacy.commission_rate_bps is not None:
        return pharmacy.commission_rate_bps
    return config.COMMISSION_DEFAULT_BPS


def save_account(db: Session, provider: PayoutProvider, *, actor: User, owner_type: str, owner_id: int,
                 owner_label: str, bank_code: str, account_number: str, account_holder: str,
                 settlement_schedule: str | None) -> dict:
    name_of_bank, account_name = resolve_name(provider, actor, bank_code, account_number)
    fp = fingerprint(bank_code, account_number)
    active = current(db, owner_type, owner_id, "active")
    pending = current(db, owner_type, owner_id, "pending_approval")

    if active is not None and active.account_fingerprint == fp:
        # Same account again: no change request (only the schedule may differ).
        if pending is not None:
            _close_pending(db, pending, actor, "superseded")
        db.commit()
        return view(active)

    row = PayoutAccount(owner_type=owner_type,
                        pharmacy_id=owner_id if owner_type == "pharmacy" else None,
                        courier_user_id=owner_id if owner_type == "courier" else None,
                        bank_code=bank_code, bank_name=name_of_bank, account_name=account_name,
                        account_last4=account_number[-4:], account_fingerprint=fp,
                        account_holder=account_holder, settlement_schedule=settlement_schedule,
                        requested_by=actor.id)

    if active is None:
        # First account: create it at Paystack, then store it active. Nothing is
        # saved if Paystack refuses.
        try:
            if owner_type == "pharmacy":
                row.paystack_subaccount_code = provider.create_subaccount(
                    business_name=owner_label, bank_code=bank_code, account_number=account_number,
                    percentage_charge=round(config.COMMISSION_DEFAULT_BPS / 100, 2),
                    settlement_schedule=settlement_schedule or "auto")
            else:
                row.paystack_recipient_code = provider.create_recipient(
                    name=account_name, bank_code=bank_code, account_number=account_number)
        except PayoutProviderError:
            log.warning("payout: Paystack refused a new %s account", owner_type)
            raise HTTPException(502, "Paystack could not save this account. Try again shortly.")
        if pending is not None:
            _close_pending(db, pending, actor, "superseded")
        row.status = "active"
        db.add(row)
        db.flush()
        _event(db, row, actor, "created", None, row.account_last4)
        db.commit()
        _alert_owner("OSBRONT: payout account added",
                     [f"{owner_type.title()}: {owner_label}", f"Bank: {name_of_bank}",
                      f"Account ending: {row.account_last4}", "Status: active"])
        return view(row)

    # A change: waits for an admin. Payouts stay on the active account.
    if pending is not None:
        _close_pending(db, pending, actor, "superseded")
    row.status = "pending_approval"
    row.pending_account_number_enc = encrypt_secret(account_number)
    row.paystack_subaccount_code = active.paystack_subaccount_code
    db.add(row)
    db.flush()
    _event(db, row, actor, "change_requested", active.account_last4, row.account_last4)
    db.commit()
    _alert_owner("OSBRONT: payout account change waiting for approval",
                 [f"{owner_type.title()}: {owner_label}", f"Current account ending: {active.account_last4}",
                  f"Requested account ending: {row.account_last4} ({name_of_bank})",
                  "Payouts stay on the current account until an admin approves."])
    return view(active, row)


def _close_pending(db, pending: PayoutAccount, actor: User, status: str) -> None:
    pending.status = status
    pending.pending_account_number_enc = None
    pending.decided_by, pending.decided_at = actor.id, datetime.now(timezone.utc)
    db.flush()


def approve(db: Session, provider: PayoutProvider, pending: PayoutAccount, admin: User, owner_label: str) -> PayoutAccount:
    active = current(db, pending.owner_type, pending.pharmacy_id or pending.courier_user_id, "active")
    number = decrypt_secret(pending.pending_account_number_enc) if pending.pending_account_number_enc else None
    if number is None:
        raise HTTPException(409, "This change can no longer be approved; ask for it again")
    try:
        if pending.owner_type == "pharmacy":
            code = pending.paystack_subaccount_code or (active.paystack_subaccount_code if active else None)
            if code:
                provider.update_subaccount(code, business_name=owner_label, bank_code=pending.bank_code,
                                           account_number=number,
                                           settlement_schedule=pending.settlement_schedule or "auto")
            else:
                code = provider.create_subaccount(
                    business_name=owner_label, bank_code=pending.bank_code, account_number=number,
                    percentage_charge=round(config.COMMISSION_DEFAULT_BPS / 100, 2),
                    settlement_schedule=pending.settlement_schedule or "auto")
            pending.paystack_subaccount_code = code
        else:
            pending.paystack_recipient_code = provider.create_recipient(
                name=pending.account_name, bank_code=pending.bank_code, account_number=number)
    except PayoutProviderError:
        log.warning("payout: Paystack refused an approved change")
        raise HTTPException(502, "Paystack could not apply this change. Nothing was changed; try again.")
    old_last4 = active.account_last4 if active else None
    if active is not None:
        active.status = "superseded"
        db.flush()
    pending.status = "active"
    pending.pending_account_number_enc = None
    pending.decided_by, pending.decided_at = admin.id, datetime.now(timezone.utc)
    db.flush()
    _event(db, pending, admin, "approved", old_last4, pending.account_last4)
    _alert_owner("OSBRONT: payout account change approved",
                 [f"{pending.owner_type.title()}: {owner_label}", f"Old account ending: {old_last4}",
                  f"New account ending: {pending.account_last4}"])
    return pending


def reject(db: Session, pending: PayoutAccount, admin: User, reason: str, owner_label: str) -> PayoutAccount:
    pending.status = "rejected"
    pending.rejection_reason = reason
    pending.pending_account_number_enc = None
    pending.decided_by, pending.decided_at = admin.id, datetime.now(timezone.utc)
    db.flush()
    _event(db, pending, admin, "rejected", None, pending.account_last4)
    _alert_owner("OSBRONT: payout account change rejected",
                 [f"{pending.owner_type.title()}: {owner_label}", f"Rejected account ending: {pending.account_last4}"])
    return pending


def payout_ready_pharmacy_ids():
    """Pharmacies with an active payout account (sub-select)."""
    return select(PayoutAccount.pharmacy_id).where(
        PayoutAccount.owner_type == "pharmacy", PayoutAccount.status == "active",
        PayoutAccount.paystack_subaccount_code.isnot(None))
