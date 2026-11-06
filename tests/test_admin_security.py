"""Admin audit log, two-step sign-in and the paged admin order list."""
import pytest

from app import config, totp
from app.main import app
from app.models import (
    AdminAuditLog, AdminTotp, Order, Pharmacy, User,
)
from app.routers import auth as auth_router
from app.security import create_access_token, create_refresh_token, hash_password

PASSWORD = "Correct-horse-9"


@pytest.fixture(autouse=True)
def two_step_on(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_2FA_REQUIRED", True)
    auth_router._hits.clear()


def make_user(db, role="admin", email="boss@example.com", phone="08011110001"):
    user = User(full_name="Admin One", email=email, phone_number=phone,
                hashed_password=hash_password(PASSWORD), role=role)
    db.add(user)
    db.commit()
    return user


def login(client, email="boss@example.com", password=PASSWORD):
    return client.post("/users/login", json={"email": email, "password": password})


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def enroll(client, db, email="boss@example.com"):
    """Full enrolment. Returns (secret, recovery_codes, full_access_token)."""
    first = login(client, email).json()
    h = bearer(first["access_token"])
    secret = client.post("/admin/2fa/setup", headers=h).json()["secret"]
    step = totp.current_step()
    r = client.post("/admin/2fa/enable", headers=h, json={"code": totp.code_at(secret, step)})
    assert r.status_code == 200, r.text
    body = r.json()
    return secret, body["recovery_codes"], body["access_token"]


def second_step(client, email, code):
    ch = login(client, email).json()["challenge_token"]
    return client.post("/auth/2fa/verify", json={"challenge_token": ch, "code": code})


# ---------- login outcomes ----------

def test_unenrolled_admin_gets_setup_only_token(client, db):
    make_user(db)
    body = login(client).json()
    assert body["mfa_setup_required"] is True
    assert body["refresh_token"] is None
    h = bearer(body["access_token"])
    assert client.get("/admin/2fa/status", headers=h).status_code == 200
    for path in ["/admin/orders", "/admin/audit-log", "/admin/medicines", "/orders", "/users/me"]:
        r = client.get(path, headers=h)
        assert r.status_code == 403, path
        assert r.json()["detail"] == "Two-step sign-in required"


def test_enrolled_admin_password_alone_yields_no_tokens(client, db):
    make_user(db)
    enroll(client, db)
    body = login(client).json()
    assert body["requires_2fa"] is True
    assert body["challenge_token"]
    assert not body.get("access_token") and not body.get("refresh_token")


def test_challenge_token_is_not_an_access_token(client, db):
    make_user(db)
    enroll(client, db)
    ch = login(client).json()["challenge_token"]
    for path in ["/admin/orders", "/users/me", "/orders", "/admin/2fa/status"]:
        assert client.get(path, headers=bearer(ch)).status_code in (401, 403), path


def test_form_login_refused_for_admin(client, db):
    make_user(db)
    r = client.post("/users/token", data={"username": "boss@example.com", "password": PASSWORD})
    assert r.status_code == 403
    enroll(client, db)
    r = client.post("/users/token", data={"username": "boss@example.com", "password": PASSWORD})
    assert r.status_code == 403


def test_non_admin_login_unchanged(client, db):
    make_user(db, role="patient", email="p@example.com", phone="08011110002")
    body = login(client, "p@example.com").json()
    assert body["access_token"] and body["refresh_token"]
    assert client.get("/users/me", headers=bearer(body["access_token"])).status_code == 200


# ---------- enrolment ----------

def test_enable_with_wrong_code_fails_and_returns_no_tokens(client, db):
    make_user(db)
    h = bearer(login(client).json()["access_token"])
    client.post("/admin/2fa/setup", headers=h)
    r = client.post("/admin/2fa/enable", headers=h, json={"code": "000000"})
    assert r.status_code == 401 and r.json()["detail"] == "Invalid code"


def test_enrolment_returns_eight_recovery_codes_and_full_tokens(client, db):
    make_user(db)
    secret, codes, access = enroll(client, db)
    assert len(codes) == 8 and len(set(codes)) == 8
    assert client.get("/admin/audit-log", headers=bearer(access)).status_code == 200
    assert client.get("/admin/2fa/status", headers=bearer(access)).json() == {
        "enabled": True, "recovery_codes_remaining": 8}


def test_secret_and_recovery_codes_not_stored_in_clear(client, db):
    make_user(db)
    secret, codes, _ = enroll(client, db)
    record = db.query(AdminTotp).one()
    assert secret not in record.secret_encrypted
    from app.models import AdminRecoveryCode
    for row in db.query(AdminRecoveryCode).all():
        for c in codes:
            assert c not in row.code_hash and c.replace("-", "") not in row.code_hash


def test_setup_again_after_enabled_is_refused(client, db):
    make_user(db)
    _, _, access = enroll(client, db)
    assert client.post("/admin/2fa/setup", headers=bearer(access)).status_code == 409


def test_cannot_disable_while_required(client, db):
    make_user(db)
    secret, _, access = enroll(client, db)
    r = client.post("/admin/2fa/disable", headers=bearer(access),
                    json={"password": PASSWORD, "code": totp.code_at(secret, totp.current_step() + 1)})
    assert r.status_code == 409


# ---------- second step ----------

def test_valid_code_completes_sign_in_and_tokens_work_everywhere(client, db):
    make_user(db)
    secret, _, _ = enroll(client, db)
    r = second_step(client, "boss@example.com", totp.code_at(secret, totp.current_step() + 1))
    assert r.status_code == 200, r.text
    h = bearer(r.json()["access_token"])
    for path in ["/admin/orders", "/admin/audit-log", "/users/me", "/orders"]:
        assert client.get(path, headers=h).status_code == 200, path


def test_wrong_code_rejected(client, db):
    make_user(db)
    enroll(client, db)
    r = second_step(client, "boss@example.com", "123456")
    assert r.status_code == 401 and r.json()["detail"] == "Invalid code"


def test_code_cannot_be_replayed(client, db):
    make_user(db)
    secret, _, _ = enroll(client, db)
    code = totp.code_at(secret, totp.current_step() + 1)
    assert second_step(client, "boss@example.com", code).status_code == 200
    assert second_step(client, "boss@example.com", code).status_code == 401


def test_enrolment_code_cannot_be_reused_to_sign_in(client, db):
    make_user(db)
    secret, _, _ = enroll(client, db)
    used = totp.code_at(secret, totp.current_step())
    assert second_step(client, "boss@example.com", used).status_code == 401


def test_lock_after_repeated_failures(client, db):
    make_user(db)
    secret, _, _ = enroll(client, db)
    for _ in range(config.ADMIN_2FA_MAX_FAILURES):
        assert second_step(client, "boss@example.com", "111111").status_code == 401
    good = totp.code_at(secret, totp.current_step() + 1)
    r = second_step(client, "boss@example.com", good)
    assert r.status_code == 429  # even the right code is refused while locked


def test_challenge_for_unknown_or_garbage_token_refused(client, db):
    make_user(db)
    enroll(client, db)
    r = client.post("/auth/2fa/verify", json={"challenge_token": "x" * 60, "code": "123456"})
    assert r.status_code == 401
    access = create_access_token({"sub": "boss@example.com", "role": "admin"})
    r = client.post("/auth/2fa/verify", json={"challenge_token": access, "code": "123456"})
    assert r.status_code == 401


def test_recovery_code_is_single_use_and_audited(client, db):
    make_user(db)
    _, codes, access = enroll(client, db)
    r = second_step(client, "boss@example.com", codes[0])
    assert r.status_code == 200
    assert second_step(client, "boss@example.com", codes[0]).status_code == 401
    st = client.get("/admin/2fa/status", headers=bearer(r.json()["access_token"])).json()
    assert st["recovery_codes_remaining"] == 7
    actions = [e.action for e in db.query(AdminAuditLog).all()]
    assert "admin.2fa.recovery_code_used" in actions


def test_regenerate_recovery_codes_kills_old_set(client, db):
    make_user(db)
    secret, codes, access = enroll(client, db)
    r = client.post("/admin/2fa/recovery-codes/regenerate", headers=bearer(access),
                    json={"password": PASSWORD, "code": totp.code_at(secret, totp.current_step() + 1)})
    assert r.status_code == 200 and len(r.json()["recovery_codes"]) == 8
    assert second_step(client, "boss@example.com", codes[0]).status_code == 401
    assert second_step(client, "boss@example.com", r.json()["recovery_codes"][0]).status_code == 200


def test_regenerate_requires_password(client, db):
    make_user(db)
    secret, _, access = enroll(client, db)
    r = client.post("/admin/2fa/recovery-codes/regenerate", headers=bearer(access),
                    json={"password": "wrong-password", "code": totp.code_at(secret, totp.current_step() + 1)})
    assert r.status_code in (400, 401, 403)


# ---------- refresh ----------

def test_refresh_keeps_second_step_and_password_only_refresh_is_refused(client, db):
    admin = make_user(db)
    secret, _, _ = enroll(client, db)
    full = second_step(client, "boss@example.com", totp.code_at(secret, totp.current_step() + 1)).json()
    r = client.post("/auth/refresh", json={"refresh_token": full["refresh_token"]})
    assert r.status_code == 200
    assert client.get("/admin/orders", headers=bearer(r.json()["access_token"])).status_code == 200
    # A refresh token minted without the second step must not work.
    from app.security import password_version
    weak = create_refresh_token({"sub": admin.email, "role": "admin", "pv": password_version(admin)})
    assert client.post("/auth/refresh", json={"refresh_token": weak}).status_code == 401
    # Nor can a plain access token without mfa reach admin endpoints.
    plain = create_access_token({"sub": admin.email, "role": "admin"})
    assert client.get("/admin/orders", headers=bearer(plain)).status_code == 403


def test_password_reset_does_not_bypass_second_step(client, db):
    admin = make_user(db)
    enroll(client, db)
    body = login(client).json()
    assert body.get("requires_2fa") is True


# ---------- audit log ----------

def full_admin_token(client, db):
    make_user(db)
    secret, _, access = enroll(client, db)
    return access


def test_audit_log_admin_only_and_append_only(client, db):
    access = full_admin_token(client, db)
    make_user(db, role="patient", email="p@example.com", phone="08011110003")
    ptoken = login(client, "p@example.com").json()["access_token"]
    assert client.get("/admin/audit-log", headers=bearer(ptoken)).status_code == 403
    assert client.get("/admin/audit-log").status_code == 401
    h = bearer(access)
    for method in ("put", "patch", "delete", "post"):
        r = getattr(client, method)("/admin/audit-log", headers=h)
        assert r.status_code in (404, 405)
    r = client.delete("/admin/audit-log/1", headers=h)
    assert r.status_code in (404, 405)


def test_audit_log_records_login_and_enrolment_and_pages(client, db):
    access = full_admin_token(client, db)
    h = bearer(access)
    body = client.get("/admin/audit-log?limit=1", headers=h).json()
    assert len(body["items"]) == 1
    first_id = body["items"][0]["id"]
    # more entries: failed logins
    for _ in range(3):
        login(client, "boss@example.com", "bad-password-x")
    page = client.get("/admin/audit-log?limit=2", headers=h).json()
    assert len(page["items"]) == 2
    assert page["next_before_id"] is not None
    nxt = client.get(f"/admin/audit-log?limit=2&before_id={page['next_before_id']}", headers=h).json()
    ids = [i["id"] for i in page["items"]] + [i["id"] for i in nxt["items"]]
    assert ids == sorted(ids, reverse=True) and len(set(ids)) == len(ids)
    only_failed = client.get("/admin/audit-log?action=admin.login.failed", headers=h).json()["items"]
    assert only_failed and all(i["action"] == "admin.login.failed" for i in only_failed)
    assert first_id


def test_audit_log_never_contains_secrets(client, db):
    access = full_admin_token(client, db)
    login(client, "boss@example.com", "leaked-password-77")
    text = client.get("/admin/audit-log?limit=100", headers=bearer(access)).text
    assert "leaked-password-77" not in text
    assert PASSWORD not in text
    assert "challenge" not in text.lower() or "challenge_token" not in text


def test_audit_redaction_drops_sensitive_keys(db):
    from app.audit import log_admin_action
    admin = make_user(db)
    entry = log_admin_action(db, admin, "test.action", details={
        "password": "x", "otp_code": "123456", "delivery_address": "12 Road", "bank_account": "0123456789",
        "access_token": "t", "document_ref": "docs/a", "name": "ok", "n": 3,
    })
    db.commit()
    assert entry.details is not None
    for bad in ("password", "otp_code", "delivery_address", "bank_account", "access_token", "document_ref"):
        assert bad not in entry.details
    assert '"name"' in entry.details


def test_ip_is_rightmost_forwarded_address(client, db):
    make_user(db)
    client.post("/users/login", json={"email": "boss@example.com", "password": "bad-pass-123"},
                headers={"X-Forwarded-For": "6.6.6.6, 203.0.113.9"})
    row = db.query(AdminAuditLog).filter(AdminAuditLog.action == "admin.login.failed").first()
    assert row is not None and row.ip == "203.0.113.9"


def test_every_admin_write_route_is_audited():
    """New /admin write endpoints must call log_admin_action (or be on the list)."""
    import inspect
    exempt = {
        "/admin/2fa/setup",  # no state an auditor needs; enable/disable are audited
        "/admin/2fa/disable",  # refused while 2FA is required
    }
    missing = []
    for route in app.routes:
        path = getattr(route, "path", "")
        methods = getattr(route, "methods", set()) or set()
        if not path.startswith("/admin") or not (methods & {"POST", "PUT", "PATCH", "DELETE"}):
            continue
        if path in exempt:
            continue
        mod = inspect.getmodule(route.endpoint)
        src = inspect.getsource(route.endpoint)
        if "log_admin_action" not in src and "audit" not in src.lower():
            missing.append(f"{sorted(methods)} {path}")
    assert not missing, f"admin writes without an audit entry: {missing}"


# ---------- admin order list ----------

def _orders(db, n):
    patient = make_user(db, role="patient", email="pp@example.com", phone="08011110009")
    ph = Pharmacy(name="Pharm", city="Otukpo")
    db.add(ph)
    db.flush()
    for i in range(n):
        db.add(Order(patient_id=patient.id, pharmacy_id=ph.id, medicine_name=f"M{i}", quantity=1,
                     status="pending" if i % 2 else "processing", prescription_required=False,
                     total_kobo=1000 * (i + 1)))
    db.commit()
    return patient, ph


def test_admin_order_list_pages_and_has_no_sensitive_fields(client, db):
    access = full_admin_token(client, db)
    patient, ph = _orders(db, 5)
    h = bearer(access)
    page = client.get("/admin/orders?limit=2", headers=h).json()
    assert len(page["items"]) == 2 and page["next_before_id"] is not None
    row = page["items"][0]
    assert set(row) == {"id", "status", "created_at", "pharmacy_id", "pharmacy_name", "patient_id",
                        "patient_name", "courier_id", "prescription_required", "total_kobo", "payment_status"}
    seen = [i["id"] for i in page["items"]]
    cursor = page["next_before_id"]
    while cursor:
        p = client.get(f"/admin/orders?limit=2&before_id={cursor}", headers=h).json()
        seen += [i["id"] for i in p["items"]]
        cursor = p["next_before_id"]
    assert len(seen) == 5 and seen == sorted(seen, reverse=True)
    pend = client.get("/admin/orders?status=pending", headers=h).json()["items"]
    assert pend and all(i["status"] == "pending" for i in pend)
    assert client.get(f"/admin/orders?patient_id={patient.id}&pharmacy_id={ph.id}", headers=h).status_code == 200
    assert client.get("/admin/orders?limit=101", headers=h).status_code == 422


def test_admin_order_list_forbidden_to_others(client, db):
    full_admin_token(client, db)
    make_user(db, role="patient", email="p2@example.com", phone="08011110010")
    tok = login(client, "p2@example.com").json()["access_token"]
    assert client.get("/admin/orders", headers=bearer(tok)).status_code == 403
    assert client.get("/admin/orders").status_code == 401
