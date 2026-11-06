"""Partner contract rules shared by the signing and verification routes."""

import hashlib
import re

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app import config
from app.models import Contract, ContractSignature, User

ROLES = ("pharmacist", "courier")
UPLOAD_DOC_RE = re.compile(r"^docs/[0-9a-f]{32}\.(pdf|jpg|png)$")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_name(name: str) -> str:
    return " ".join(name.split()).casefold()


def names_match(typed: str, registered: str) -> bool:
    return bool(typed.strip()) and normalize_name(typed) == normalize_name(registered)


def active_contract(db: Session, role: str) -> Contract | None:
    return db.query(Contract).filter(Contract.role == role, Contract.active.is_(True)).first()


def signature_for(db: Session, user_id: int, contract_id: int) -> ContractSignature | None:
    return (
        db.query(ContractSignature)
        .filter(ContractSignature.user_id == user_id, ContractSignature.contract_id == contract_id)
        .first()
    )


def has_signed_active(db: Session, user: User) -> bool:
    if user.role not in ROLES:
        return False
    contract = active_contract(db, user.role)
    return contract is not None and signature_for(db, user.id, contract.id) is not None


def contract_status(db: Session, user: User) -> dict:
    """Admin-facing summary for the verification queue."""
    contract = active_contract(db, user.role)
    sig = signature_for(db, user.id, contract.id) if contract else None
    return {
        "signed": sig is not None,
        "contract_version": contract.version if contract else None,
        "signed_at": sig.signed_at if sig else None,
        "method": sig.method if sig else None,
        "document_reference": sig.document_reference if sig else None,
    }


def ensure_signed_before_approval(db: Session, user: User) -> None:
    """Server-side approval gate. Called before the status change is made."""
    if not config.PARTNER_CONTRACT_REQUIRED:
        return
    if active_contract(db, user.role) is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "No active contract for this role")
    if not has_signed_active(db, user):
        raise HTTPException(status.HTTP_409_CONFLICT, "Contract not signed")


def is_draft(text: str) -> bool:
    return text.lstrip().upper().startswith(config.CONTRACT_DRAFT_PREFIX.upper())
