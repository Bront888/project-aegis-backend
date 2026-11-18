"""Pre-launch mode: a route allowlist in front of the whole API.

Anything not listed answers 404, exactly like a route that does not exist,
so the closed parts of the API (sign-up, orders, payments, uploads, docs)
cannot be reached at all. Admin-only sign-in is enforced in the auth code.
"""

import re

from starlette.responses import JSONResponse

from app import config

_ID = r"[1-9]\d{0,9}"
_ALLOW: list[tuple[set[str], re.Pattern]] = [
    ({"GET", "HEAD"}, re.compile(r"^/(health)?$")),
    ({"GET"}, re.compile(r"^/app/min-version$")),
    ({"GET"}, re.compile(rf"^/locations/(nearest-town|states|states/{_ID}/lgas|lgas/{_ID}/towns|towns/{_ID})$")),
    ({"POST"}, re.compile(r"^/coverage/waitlist$")),
    ({"POST"}, re.compile(r"^/users/login$")),
    ({"GET"}, re.compile(r"^/users/me$")),
    ({"POST"}, re.compile(r"^/auth/(refresh|2fa/verify)$")),
    ({"GET", "POST"}, re.compile(r"^/admin/2fa/(status|setup|enable|recovery-codes/regenerate|disable)$")),
    ({"GET", "POST"}, re.compile(r"^/admin/waitlist/(demand|export|remove)$")),
    ({"GET"}, re.compile(r"^/admin/audit-log$")),
    ({"GET", "POST", "PUT"}, re.compile(rf"^/admin/locations/(towns|towns/{_ID}|town-requests|town-requests/{_ID}/resolve)$")),
]


def allowed(method: str, path: str) -> bool:
    for methods, pattern in _ALLOW:
        if pattern.match(path) and (method in methods or method == "OPTIONS"):
            return True
    return False


class PrelaunchGate:
    """Pure ASGI middleware; reads the setting on every request."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and config.PRELAUNCH_MODE \
                and not allowed(scope["method"], scope["path"]):
            await JSONResponse({"detail": "Not Found"}, status_code=404)(scope, receive, send)
            return
        await self.app(scope, receive, send)


def admin_only_refusal(role: str | None) -> bool:
    """True when this account may not sign in while pre-launch mode is on."""
    return config.PRELAUNCH_MODE and role != "admin"
