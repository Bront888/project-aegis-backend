"""Small per-IP limiter for public read endpoints (catalog, coverage).

In-process, so it is per server instance. Staging and the launch setup run
one instance; revisit (shared store) if more instances are added.
"""

import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from app import config
from app.audit import client_ip

_WINDOW = 60.0
_hits: dict[str, deque] = defaultdict(deque)


def public_read_limit(request: Request) -> None:
    key = client_ip(request) or "unknown"
    now = time.monotonic()
    hits = _hits[key]
    while hits and now - hits[0] > _WINDOW:
        hits.popleft()
    if len(hits) >= config.PUBLIC_READS_PER_MINUTE:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests, try again later")
    hits.append(now)
    if len(_hits) > 50_000:  # keep memory bounded under address spraying
        _hits.clear()


def reset() -> None:
    _hits.clear()
