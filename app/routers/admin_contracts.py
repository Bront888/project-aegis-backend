"""Admin: contract versions and paper signatures. Every write is audited."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import config, crud
from app.audit import log_admin_action
from app.contracts import (
    ROLES, UPLOAD_DOC_RE, active_contract, contract_status, is_draft, names_match,
    sha256_text, signature_for,
)
from app.dependencies import get_db
from app.models import Contract, ContractSignature, User
from app.security import require_admin
from app.storage import FileNotFound, Storage, StorageError, get_storage

router = APIRouter(prefix="/admin", tags=["Admin Contracts"])


class ContractCreate(BaseModel):
    role: str = Field(pattern="^(pharmacist|courier)$")
    text: str
    activate: bool = False


class ContractSummary(BaseModel):
    id: int
    role: str
    version: int
    active: bool
    is_draft: bool
    chars: int
    text_sha256: str
    created_at: datetime


class ContractDetail(ContractSummary):
    text: str


class PaperSignature(BaseModel):
    contract_id: int
    signed_name: str = Field(min_length=2, max_length=120)
    document_reference: str = Field(max_length=80)


class SignatureStatus(BaseModel):
    signed: bool
    contract_version: int | None
    signed_at: datetime | None
    method: str | None
    document_reference: str | None


def _summary(c: Contract) -> dict:
    return dict(id=c.id, role=c.role, version=c.version, active=c.active, is_draft=is_draft(c.text),
                chars=len(c.text), text_sha256=c.text_sha256, created_at=c.created_at)


def _refuse_draft_in_production(text: str) -> None:
    if config.APP_ENV == "production" and is_draft(text):
        raise HTTPException(409, "A draft contract cannot be activated in production")


@router.post("/contracts", response_model=ContractDetail, status_code=201)
def create_contract(
    payload: ContractCreate,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    text = payload.text.replace("\r\n", "\n").strip()
    if not (config.CONTRACT_MIN_CHARS <= len(text) <= config.CONTRACT_MAX_CHARS):
        raise HTTPException(
            422, f"Contract text must be {config.CONTRACT_MIN_CHARS} to {config.CONTRACT_MAX_CHARS} characters")
    if "\x00" in text:
        raise HTTPException(422, "Contract text contains invalid characters")
    if payload.activate:
        _refuse_draft_in_production(text)

    last = (db.query(Contract).filter(Contract.role == payload.role)
            .order_by(Contract.version.desc()).first())
    contract = Contract(role=payload.role, version=(last.version + 1) if last else 1, text=text,
                        text_sha256=sha256_text(text), active=False, created_by=admin.id)
    db.add(contract)
    db.flush()
    if payload.activate:
        _switch_active(db, contract)
    log_admin_action(db, admin, "contract.create", target_type="contract", target_id=contract.id,
                     summary=f"Added {payload.role} contract version {contract.version}",
                     details={"role": payload.role, "version": contract.version,
                              "activated": payload.activate, "chars": len(text)}, request=request)
    db.commit()
    return ContractDetail(**_summary(contract), text=contract.text)


def _switch_active(db: Session, contract: Contract) -> None:
    current = active_contract(db, contract.role)
    if current is not None and current.id != contract.id:
        current.active = False
        db.flush()  # the one-active-per-role index must see the old row off first
    contract.active = True
    db.flush()


@router.get("/contracts", response_model=list[ContractSummary])
def list_contracts(
    role: str | None = Query(None, pattern="^(pharmacist|courier)$"),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    query = db.query(Contract)
    if role:
        query = query.filter(Contract.role == role)
    return [_summary(c) for c in query.order_by(Contract.role, Contract.version.desc()).all()]


@router.get("/contracts/{contract_id}", response_model=ContractDetail)
def get_contract(contract_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    contract = db.get(Contract, contract_id)
    if contract is None:
        raise HTTPException(404, "Contract not found")
    return ContractDetail(**_summary(contract), text=contract.text)


@router.post("/contracts/{contract_id}/activate", response_model=ContractSummary)
def activate_contract(
    contract_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    contract = db.get(Contract, contract_id)
    if contract is None:
        raise HTTPException(404, "Contract not found")
    _refuse_draft_in_production(contract.text)
    previous = active_contract(db, contract.role)
    _switch_active(db, contract)
    log_admin_action(db, admin, "contract.activate", target_type="contract", target_id=contract.id,
                     summary=f"Activated {contract.role} contract version {contract.version}",
                     details={"role": contract.role, "version": contract.version,
                              "previous_version": previous.version if previous else None}, request=request)
    db.commit()
    return _summary(contract)


@router.get("/users/{user_id}/contract-signature", response_model=SignatureStatus)
def get_signature_status(user_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    user = db.get(User, user_id)
    if user is None or user.role not in ROLES:
        raise HTTPException(404, "Applicant not found")
    return contract_status(db, user)


@router.post("/users/{user_id}/contract-signature", response_model=SignatureStatus, status_code=201)
def record_paper_signature(
    user_id: int,
    payload: PaperSignature,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
    storage: Storage = Depends(get_storage),
):
    user = db.get(User, user_id)
    if user is None or user.role not in ROLES:
        raise HTTPException(404, "Applicant not found")
    state = crud.get_verification_state(db=db, user=user)
    if state is None or state[0] != "pending":
        raise HTTPException(409, "This application is not waiting for review")
    contract = db.get(Contract, payload.contract_id)
    if contract is None or contract.role != user.role:
        raise HTTPException(404, "Contract not found")
    if not contract.active:
        raise HTTPException(409, "This contract version is no longer current")
    if not names_match(payload.signed_name, user.full_name):
        raise HTTPException(422, "Name does not match the registered name")
    if not UPLOAD_DOC_RE.match(payload.document_reference):
        raise HTTPException(422, "document_reference must be an uploaded document")
    try:
        storage.load(payload.document_reference)
    except FileNotFound:
        raise HTTPException(422, "The scanned document was not found; upload it first")
    except StorageError:
        raise HTTPException(502, "Could not check the scanned document")
    if signature_for(db, user.id, contract.id) is not None:
        raise HTTPException(409, "Already signed")

    db.add(ContractSignature(
        user_id=user.id, contract_id=contract.id, text_sha256=contract.text_sha256,
        signed_name=payload.signed_name.strip(), method="paper", signed_at=datetime.now(timezone.utc),
        document_reference=payload.document_reference, recorded_by=admin.id,
    ))
    log_admin_action(db, admin, "contract.paper_signature", target_type=user.role, target_id=user.id,
                     summary=f"Recorded paper signature, version {contract.version}",
                     details={"contract_id": contract.id, "version": contract.version}, request=request)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Already signed")
    return contract_status(db, user)
