"""Append-only admin audit trail.

log_admin_action() only adds a row to the caller's session; the caller's own
commit persists it together with the change it describes. Entries are
redacted here, so a careless call site cannot store a secret.
"""

import json
import re

from fastapi import Request
from sqlalchemy.orm import Session

from app.models import AdminAuditLog, User

_SENSITIVE_KEY = re.compile(
    r"pass|token|secret|code|address|account|document|iban|bvn|nin|reference|key",
    re.IGNORECASE,
)
_MAX_VALUE = 200
_MAX_DETAILS = 2000


def client_ip(request: Request | None) -> str | None:
    """Address as seen by the server. Behind a proxy the right-most
    X-Forwarded-For entry is the one the proxy itself appended."""
    if request is None:
        return None
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[-1].strip()[:64] or None
    return request.client.host if request.client else None


def _clean(details: dict | None) -> str | None:
    if not details:
        return None
    safe = {}
    for key, value in details.items():
        if _SENSITIVE_KEY.search(str(key)):
            continue
        if isinstance(value, (int, float, bool)) or value is None:
            safe[str(key)] = value
        else:
            safe[str(key)] = str(value)[:_MAX_VALUE]
    text = json.dumps(safe, default=str)
    return text[:_MAX_DETAILS] if len(text) <= _MAX_DETAILS else json.dumps({"truncated": True})


def log_admin_action(
    db: Session,
    admin: User,
    action: str,
    *,
    target_type: str | None = None,
    target_id: int | None = None,
    summary: str = "",
    details: dict | None = None,
    request: Request | None = None,
) -> AdminAuditLog:
    entry = AdminAuditLog(
        admin_id=admin.id,
        admin_email=admin.email,
        action=action,
        target_type=target_type,
        target_id=target_id,
        summary=summary[:200],
        details=_clean(details),
        ip=client_ip(request),
    )
    db.add(entry)
    return entry
