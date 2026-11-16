"""Admin management of the master medicine catalog."""

import csv
import io

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import ValidationError
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.catalog_schemas import (
    ImportResult,
    ImportRowError,
    MedicineAdminResponse,
    MedicineCreate,
    MedicineUpdate,
)
from app.audit import log_admin_action
from app.dependencies import get_db
from app.models import Medicine, MedicineAudit, User
from app.routers.catalog import MAX_SEARCH_LENGTH, like_pattern
from app.security import require_admin

router = APIRouter(prefix="/admin/medicines", tags=["Admin Medicines"])

MAX_IMPORT_BYTES = 1_000_000
MAX_IMPORT_ROWS = 2000
IMPORT_COLUMNS = {
    "name", "generic_name", "category", "strength",
    "dosage_form", "description", "requires_prescription", "pack",
}
_TRUE = {"true", "yes", "1", "y"}
_FALSE = {"false", "no", "0", "n"}


def _audit(db: Session, medicine_id: int, admin: User, field: str, old, new) -> None:
    db.add(
        MedicineAudit(
            medicine_id=medicine_id,
            changed_by=admin.id,
            field=field,
            old_value=None if old is None else str(old),
            new_value=None if new is None else str(new),
        )
    )


@router.get("", response_model=list[MedicineAdminResponse])
def list_admin_medicines(
    search: str | None = Query(None, max_length=MAX_SEARCH_LENGTH),
    include_inactive: bool = True,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0, le=100_000),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    query = db.query(Medicine)
    if not include_inactive:
        query = query.filter(Medicine.is_active.is_(True))
    if search:
        query = query.filter(Medicine.name.ilike(like_pattern(search.strip()), escape="\\"))
    return query.order_by(func.lower(Medicine.name), Medicine.id).limit(limit).offset(offset).all()


@router.post("", response_model=MedicineAdminResponse, status_code=201)
def create_medicine(
    payload: MedicineCreate,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    medicine = Medicine(**payload.model_dump())
    db.add(medicine)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A medicine with this name, strength and form already exists")
    if not medicine.requires_prescription:
        _audit(db, medicine.id, admin, "requires_prescription", None, False)
    log_admin_action(
        db, admin, "medicine.create", target_type="medicine", target_id=medicine.id,
        summary=f"Added {medicine.name}",
        details={"name": medicine.name, "requires_prescription": medicine.requires_prescription},
        request=request,
    )
    db.commit()
    db.refresh(medicine)
    return medicine


@router.put("/{medicine_id}", response_model=MedicineAdminResponse)
def update_medicine(
    medicine_id: int,
    payload: MedicineUpdate,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    medicine = db.query(Medicine).filter(Medicine.id == medicine_id).first()
    if medicine is None:
        raise HTTPException(404, "Medicine not found")

    changes = payload.model_dump(exclude_unset=True)
    change_log: dict = {}
    for field, value in changes.items():
        if value is None and field in {"name", "category", "strength", "dosage_form",
                                       "requires_prescription", "is_active"}:
            raise HTTPException(422, f"{field} cannot be null")
        old = getattr(medicine, field)
        if old != value and field in {"requires_prescription", "is_active"}:
            _audit(db, medicine.id, admin, field, old, value)
        if old != value:
            change_log[f"old_{field}"] = old
            change_log[f"new_{field}"] = value
        setattr(medicine, field, value)
    if change_log:
        log_admin_action(
            db, admin, "medicine.update", target_type="medicine", target_id=medicine.id,
            summary=f"Edited {medicine.name}", details=change_log, request=request,
        )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A medicine with this name, strength and form already exists")
    db.refresh(medicine)
    return medicine


def _parse_bool(raw: str) -> bool:
    value = raw.strip().lower()
    if value == "":
        return True  # fail-safe: blank means prescription required
    if value in _TRUE:
        return True
    if value in _FALSE:
        return False
    raise ValueError("requires_prescription must be true or false")


@router.post("/import", response_model=ImportResult)
async def import_medicines(
    request: Request,
    file: UploadFile = File(...),
    dry_run: bool = Form(True),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    raw = await file.read(MAX_IMPORT_BYTES + 1)
    if len(raw) > MAX_IMPORT_BYTES:
        raise HTTPException(413, "CSV is too large (max 1 MB)")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "CSV must be UTF-8 encoded")

    reader = csv.DictReader(io.StringIO(text))
    headers = {h.strip().lower() for h in (reader.fieldnames or []) if h}
    if "name" not in headers:
        raise HTTPException(422, "CSV must have a 'name' column")
    unknown = headers - IMPORT_COLUMNS
    if unknown:
        raise HTTPException(422, f"Unknown columns: {', '.join(sorted(unknown))}")

    errors: list[ImportRowError] = []
    valid: list[MedicineCreate] = []
    seen: set[tuple[str, str, str]] = set()
    total_rows = 0

    for line_no, row in enumerate(reader, start=2):
        total_rows += 1
        if total_rows > MAX_IMPORT_ROWS:
            raise HTTPException(422, f"Too many rows (max {MAX_IMPORT_ROWS})")
        cells = {(k or "").strip().lower(): (v or "") for k, v in row.items() if k}
        try:
            data = {k: cells.get(k, "") for k in IMPORT_COLUMNS if k != "requires_prescription"}
            data["generic_name"] = data["generic_name"] or None
            data["description"] = data["description"] or None
            data["pack"] = data["pack"] or None
            data["category"] = data["category"] or "General"
            item = MedicineCreate(
                **data,
                requires_prescription=_parse_bool(cells.get("requires_prescription", "")),
            )
        except (ValidationError, ValueError) as exc:
            message = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
            errors.append(ImportRowError(row=line_no, message=message))
            continue

        key = (item.name.lower(), item.strength.lower(), item.dosage_form.lower())
        if key in seen:
            errors.append(ImportRowError(row=line_no, message="duplicate row in file"))
            continue
        seen.add(key)
        exists = (
            db.query(Medicine.id)
            .filter(
                func.lower(Medicine.name) == key[0],
                func.lower(Medicine.strength) == key[1],
                func.lower(Medicine.dosage_form) == key[2],
            )
            .first()
        )
        if exists:
            errors.append(ImportRowError(row=line_no, message="already in the catalog"))
            continue
        valid.append(item)

    commit = (not dry_run) and not errors and bool(valid)
    if commit:
        for item in valid:
            medicine = Medicine(**item.model_dump())
            db.add(medicine)
            db.flush()
            if not medicine.requires_prescription:
                _audit(db, medicine.id, admin, "requires_prescription", None, False)
        log_admin_action(
            db, admin, "medicine.import", target_type="medicine", target_id=None,
            summary=f"Imported {len(valid)} medicines", details={"rows": len(valid)},
            request=request,
        )
        db.commit()

    return ImportResult(
        dry_run=dry_run,
        committed=commit,
        total_rows=total_rows,
        valid_rows=len(valid),
        created=len(valid) if commit else 0,
        errors=errors,
    )
