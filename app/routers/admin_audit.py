"""Read-only view of the admin audit trail."""

import json
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.models import AdminAuditLog, User
from app.security import require_admin

router = APIRouter(prefix="/admin/audit-log", tags=["Admin Audit Log"])


class AuditEntry(BaseModel):
    id: int
    created_at: datetime
    admin_id: int | None
    admin_email: str
    action: str
    target_type: str | None
    target_id: int | None
    summary: str
    details: dict | None
    ip: str | None


class AuditPage(BaseModel):
    items: list[AuditEntry]
    next_before_id: int | None


def _details(raw: str | None) -> dict | None:
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


@router.get("", response_model=AuditPage)
def list_audit_log(
    action: str | None = Query(None, max_length=60),
    admin_id: int | None = Query(None, ge=1),
    target_type: str | None = Query(None, max_length=40),
    target_id: int | None = Query(None, ge=1),
    from_: date | None = Query(None, alias="from"),
    to: date | None = None,
    limit: int = Query(50, ge=1, le=100),
    before_id: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    query = db.query(AdminAuditLog)
    if action:
        query = query.filter(AdminAuditLog.action == action)
    if admin_id is not None:
        query = query.filter(AdminAuditLog.admin_id == admin_id)
    if target_type:
        query = query.filter(AdminAuditLog.target_type == target_type)
    if target_id is not None:
        query = query.filter(AdminAuditLog.target_id == target_id)
    if from_ is not None:
        query = query.filter(AdminAuditLog.created_at >= datetime.combine(from_, datetime.min.time()))
    if to is not None:
        query = query.filter(
            AdminAuditLog.created_at < datetime.combine(to + timedelta(days=1), datetime.min.time())
        )
    if before_id is not None:
        query = query.filter(AdminAuditLog.id < before_id)

    rows = query.order_by(AdminAuditLog.id.desc()).limit(limit + 1).all()
    page = rows[:limit]
    return AuditPage(
        items=[
            AuditEntry(
                id=r.id, created_at=r.created_at, admin_id=r.admin_id, admin_email=r.admin_email,
                action=r.action, target_type=r.target_type, target_id=r.target_id,
                summary=r.summary, details=_details(r.details), ip=r.ip,
            )
            for r in page
        ],
        next_before_id=page[-1].id if len(rows) > limit else None,
    )
