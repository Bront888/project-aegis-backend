"""Partner contract: read the current text and sign it (own account only)."""

import time
from collections import defaultdict, deque
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import config, crud
from app.audit import client_ip
from app.contract_pdf import render_contract_pdf
from app.contracts import (
    ROLES, active_contract, is_draft, names_match, signature_for,
)
from app.dependencies import get_db
from app.models import Contract, ContractSignature, User
from app.security import get_current_active_user
from app.storage import Storage, StorageError, get_storage
import secrets

router = APIRouter(prefix="/contracts", tags=["Partner Contracts"])

_WINDOW_SECONDS = 3600
_MAX_SIGN_ATTEMPTS = 10
_attempts: dict[int, deque] = defaultdict(deque)


def _throttle(user_id: int) -> None:
    now = time.monotonic()
    hits = _attempts[user_id]
    while hits and now - hits[0] > _WINDOW_SECONDS:
        hits.popleft()
    if len(hits) >= _MAX_SIGN_ATTEMPTS:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts, try again later")
    hits.append(now)


class CurrentContract(BaseModel):
    contract_id: int
    version: int
    text: str


class SignRequest(BaseModel):
    signed_name: str = Field(min_length=2, max_length=120)
    agree: bool


class SignResponse(BaseModel):
    signed_at: datetime
    version: int


@router.get("/current", response_model=CurrentContract)
def current_contract(
    role: str = Query(..., pattern="^(pharmacist|courier)$"),
    user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    # Applicants read their own role's contract only; admins may read either.
    if user.role != "admin" and user.role != role:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
    contract = active_contract(db, role)
    if contract is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No contract is available yet")
    return CurrentContract(contract_id=contract.id, version=contract.version, text=contract.text)


@router.post("/{contract_id}/sign", response_model=SignResponse)
def sign_contract(
    contract_id: int,
    payload: SignRequest,
    request: Request,
    user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    storage: Storage = Depends(get_storage),
):
    if user.role not in ROLES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
    state = crud.get_verification_state(db=db, user=user)
    if state is None or state[0] != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "Your application is not waiting for review")
    _throttle(user.id)

    contract = db.get(Contract, contract_id)
    if contract is None or contract.role != user.role:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Contract not found")
    if not contract.active:
        raise HTTPException(status.HTTP_409_CONFLICT, "This contract version is no longer current")
    if config.APP_ENV == "production" and is_draft(contract.text):
        raise HTTPException(status.HTTP_409_CONFLICT, "This contract is a draft and cannot be signed")
    if not payload.agree:
        raise HTTPException(422, "You must agree to sign")
    if not names_match(payload.signed_name, user.full_name):
        raise HTTPException(422, "Name does not match your registered name")
    if signature_for(db, user.id, contract.id) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Already signed")

    signed_at = datetime.now(timezone.utc)
    pdf = render_contract_pdf(
        f"OSBRONT partner contract ({user.role}), version {contract.version}",
        contract.text,
        [
            "----------------------------------------",
            f"Signed electronically by: {payload.signed_name.strip()}",
            f"Account: #{user.id}, {user.email}",
            f"Signed at (UTC): {signed_at.strftime('%Y-%m-%d %H:%M:%S')}",
            f"Contract version: {contract.version}",
            f"SHA-256 of the contract text: {contract.text_sha256}",
        ],
    )
    reference = f"docs/{secrets.token_hex(16)}.pdf"
    try:
        storage.save(reference, pdf, "application/pdf")
    except StorageError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Could not store the signed copy") from exc

    db.add(ContractSignature(
        user_id=user.id, contract_id=contract.id, text_sha256=contract.text_sha256,
        signed_name=payload.signed_name.strip(), method="electronic", signed_at=signed_at,
        ip=client_ip(request), user_agent=(request.headers.get("user-agent") or "")[:300] or None,
        document_reference=reference,
    ))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Already signed")
    return SignResponse(signed_at=signed_at, version=contract.version)
