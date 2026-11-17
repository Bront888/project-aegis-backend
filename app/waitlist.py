"""Waiting list rules (#8 section 2).

The contact is personal data: it is validated, stored only with consent,
encrypted at rest, never logged and never returned except by the
owner-only export.
"""

import hashlib
import hmac
import logging
import re
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import HTTPException

from app import config
from app.totp import encrypt_secret

log = logging.getLogger("app.waitlist")

ROLES = ("patient", "pharmacy", "rider")
CONTACT_ERROR = "Enter a Nigerian phone number or an email address"
CONSENT_ERROR = "Tick the box so we can keep your phone number or email"
BOT_ERROR = "The bot check did not pass. Reload the page and try again."
UNAVAILABLE = "The waiting list is not open yet"
TURNSTILE_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"

_PHONE = re.compile(r"^(?:\+?234|0)([789][01]\d{8})$")
_EMAIL = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]{1,63}(?:\.[A-Za-z0-9\-]{1,63})+$")

_hits: dict[str, deque] = defaultdict(deque)


def throttle(ip: str | None) -> None:
    """Every attempt counts, valid or not, so the form cannot be used to test numbers."""
    key = ip or "unknown"
    now = time.monotonic()
    hits = _hits[key]
    while hits and now - hits[0] > 3600:
        hits.popleft()
    if len(hits) >= config.WAITLIST_PER_HOUR:
        raise HTTPException(429, "Too many requests, try again later")
    hits.append(now)
    if len(_hits) > 50_000:
        _hits.clear()


def reset_throttle() -> None:
    _hits.clear()


def normalise_contact(raw: str) -> tuple[str, str]:
    """('phone', '+234...') or ('email', 'a@b.c'). 422 with a fixed text otherwise."""
    value = raw.strip()
    if "@" in value:
        if len(value) > 254 or not _EMAIL.match(value):
            raise HTTPException(422, CONTACT_ERROR)
        return "email", value.lower()
    digits = re.sub(r"[\s\-().]", "", value)
    m = _PHONE.match(digits)
    if not m:
        raise HTTPException(422, CONTACT_ERROR)
    return "phone", "+234" + m.group(1)


def contact_fingerprint(contact: str) -> str:
    key = hashlib.sha256(f"waitlist-fp:{config.SECRET_KEY}".encode()).digest()
    return hmac.new(key, contact.encode(), hashlib.sha256).hexdigest()


def encrypt_contact(contact: str) -> str:
    return encrypt_secret(contact)


def check_bot(token: str | None, ip: str | None) -> None:
    secret = config.TURNSTILE_SECRET_KEY
    if not secret:
        if config.APP_ENV == "production":
            raise HTTPException(503, UNAVAILABLE)
        return
    if not token or len(token) > 2048:
        raise HTTPException(400, BOT_ERROR)
    data = {"secret": secret, "response": token}
    if ip:
        data["remoteip"] = ip
    try:
        r = httpx.post(TURNSTILE_URL, data=data, timeout=5.0)
        ok = r.status_code == 200 and r.json().get("success") is True
    except (httpx.HTTPError, ValueError):
        log.warning("waitlist: bot check unavailable")
        raise HTTPException(503, "Try again in a minute")
    if not ok:
        raise HTTPException(400, BOT_ERROR)


def purge_expired(db) -> None:
    from app.models import WaitlistEntry

    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=config.WAITLIST_RETENTION_DAYS)
    db.query(WaitlistEntry).filter(WaitlistEntry.created_at < cutoff).delete(synchronize_session=False)
