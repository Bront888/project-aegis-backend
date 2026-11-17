"""Pre-launch mode: only the town lists, the waiting list and admin screens."""
import pytest

from app import config
from app.main import app
from app.prelaunch import allowed
from app.security import create_access_token, create_refresh_token
from tests.test_locations import chain, geo, h, mk_user  # noqa: F401


@pytest.fixture
def pre(monkeypatch):
    monkeypatch.setattr(config, "PRELAUNCH_MODE", True)


def test_open_routes_work(client, geo, pre):
    assert client.get("/locations/states").status_code == 200
    assert client.get(f"/locations/states/{geo['benue'].id}/lgas").status_code == 200
    assert client.get(f"/locations/lgas/{geo['oturkpo'].id}/towns").status_code == 200
    assert client.get(f"/locations/towns/{geo['otukpo'].id}").status_code == 200
    assert client.get("/app/min-version").status_code == 200
    assert client.get("/health").status_code == 200
    assert client.post("/coverage/waitlist", json={**chain(geo), "contact": "ada@example.com", "consent": True}).status_code == 204
    assert client.get("/admin/waitlist/demand", headers=h(geo["admin"])).status_code == 200
    assert client.get("/admin/audit-log", headers=h(geo["admin"])).status_code == 200


@pytest.mark.parametrize("method,path", [
    ("POST", "/users/register"), ("POST", "/users/register/pharmacist"), ("POST", "/users/register/courier"),
    ("POST", "/users/token"), ("POST", "/auth/forgot-password"), ("POST", "/uploads"),
    ("GET", "/catalog/medicines"), ("GET", "/catalog/offers"), ("GET", "/pharmacies"),
    ("POST", "/orders/checkout"), ("GET", "/orders"), ("POST", "/payments/orders/1"),
    ("POST", "/payments/webhooks/paystack"), ("GET", "/coverage/towns"), ("GET", "/coverage/check"),
    ("GET", "/docs"), ("GET", "/openapi.json"), ("GET", "/redoc"),
    ("GET", "/admin/orders"), ("GET", "/admin/verifications/pharmacists"), ("POST", "/admin/medicines"),
    ("GET", "/locations/states/1/lgas/../../x"), ("POST", "/locations/town-requests"),
    ("PATCH", "/users/me"), ("DELETE", "/admin/waitlist/remove"),
])
def test_closed_routes_404(client, geo, pre, method, path):
    r = client.request(method, path, headers=h(geo["admin"]))
    assert r.status_code == 404 and r.json() == {"detail": "Not Found"}


def test_preflight_only_for_open_routes(client, pre):
    pf = {"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"}
    assert client.options("/coverage/waitlist", headers=pf).status_code == 200
    assert client.options("/orders/checkout", headers=pf).status_code == 404


def test_only_admins_sign_in(client, geo, db, pre):
    assert client.post("/users/login", json={"email": "pat@x.com", "password": "Passw0rd!x"}).status_code == 401
    assert client.post("/users/login", json={"email": "admin@x.com", "password": "Passw0rd!x"}).status_code == 200
    # A patient token or refresh token issued before pre-launch mode stops working.
    assert client.get("/users/me", headers=h(geo["patient"])).status_code == 401
    rt = create_refresh_token(data={"sub": "pat@x.com", "role": "patient", "pv": None})
    assert client.post("/auth/refresh", json={"refresh_token": rt}).status_code == 401
    assert client.get("/users/me", headers=h(geo["admin"])).status_code == 200


def test_off_by_default(client, geo):
    assert config.PRELAUNCH_MODE is False
    assert client.get("/coverage/towns").status_code == 200
    assert client.post("/users/login", json={"email": "pat@x.com", "password": "Passw0rd!x"}).status_code == 200


def test_every_admin_route_in_allowlist_exists():
    """Guards against typos: each allowlisted admin path matches a real route."""
    spec = app.openapi()["paths"]
    paths = {(m.upper(), path) for path, ops in spec.items() for m in ops}
    for m, p in [("GET", "/admin/waitlist/demand"), ("GET", "/admin/waitlist/export"),
                 ("POST", "/admin/waitlist/remove"), ("POST", "/admin/locations/towns"),
                 ("PUT", "/admin/locations/towns/{town_id}"), ("POST", "/admin/2fa/enable"),
                 ("POST", "/auth/2fa/verify"), ("GET", "/admin/audit-log")]:
        assert (m, p) in paths, (m, p)
    assert allowed("PUT", "/admin/locations/towns/5") and not allowed("DELETE", "/admin/locations/towns/5")
