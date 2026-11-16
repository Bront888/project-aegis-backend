"""Pharmacy open/closed (16 Nov). No background job: the auto-close time is
turned into an `open_until` moment when the pharmacy opens, and every read
compares it with the clock."""

from datetime import datetime, time, timedelta, timezone

from sqlalchemy import or_

from app.models import Pharmacy

LAGOS = timezone(timedelta(hours=1))
CLOSED = "This pharmacy is closed now"


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def is_open(pharmacy: Pharmacy, now: datetime | None = None) -> bool:
    now = now or utcnow()
    if not pharmacy.open_flag:
        return False
    return pharmacy.open_until is None or now < pharmacy.open_until


def open_now_filter(now: datetime | None = None):
    now = now or utcnow()
    return Pharmacy.open_flag.is_(True) & or_(Pharmacy.open_until.is_(None), Pharmacy.open_until > now)


def next_close(auto_close: time | None, now: datetime | None = None) -> datetime | None:
    """The next Lagos `auto_close` after now, as naive UTC. None: no auto-close."""
    if auto_close is None:
        return None
    now = now or utcnow()
    local_now = now.replace(tzinfo=timezone.utc).astimezone(LAGOS)
    candidate = local_now.replace(hour=auto_close.hour, minute=auto_close.minute, second=0, microsecond=0)
    if candidate <= local_now:
        candidate += timedelta(days=1)
    return candidate.astimezone(timezone.utc).replace(tzinfo=None)


def set_open(pharmacy: Pharmacy, open_: bool, now: datetime | None = None) -> None:
    now = now or utcnow()
    pharmacy.open_flag = open_
    pharmacy.open_until = next_close(pharmacy.auto_close_time, now) if open_ else None
    pharmacy.open_changed_at = now


def view(pharmacy: Pharmacy) -> dict:
    return {"pharmacy_id": pharmacy.id, "is_open": is_open(pharmacy),
            "open_until": pharmacy.open_until,
            "auto_close_time": pharmacy.auto_close_time.strftime("%H:%M") if pharmacy.auto_close_time else None,
            "open_changed_at": pharmacy.open_changed_at}
