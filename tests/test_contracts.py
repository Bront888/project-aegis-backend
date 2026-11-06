"""Partner contracts: versions, signing, paper signatures and the approval gate."""
import secrets
from datetime import date

import pytest

from app import config
from app.contract_pdf import render_contract_pdf
from app.main import app
from app.models import (
    AdminAuditLog, Contract, ContractSignature, CourierProfile, PharmacistProfile, Pharmacy, User,
)
from app.security import hash_password
from app.storage import FileNotFound, get_storage

PW = "Partner-pass-123"
TEXT = ("PARTNER AGREEMENT. " * 20).strip()


class FakeStorage:
    def __init__(self):
        self.files = {}

    def save(self, key, data, content_type):
        self.files[key] = (data, content_type)

    def load(self, key):
        if key not in self.files:
            raise FileNotFound(key)
        return self.files[key]


@pytest.fixture(autouse=True)
def storage():
    fake = FakeStorage()
    app.dependency_overrides[get_storage] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_storage, None)


@pytest.fixture(autouse=True)
def gate_on(monkeypatch):
    monkeypatch.setattr(config, "PARTNER_CONTRACT_REQUIRED", True)
    from app.routers import contracts as contracts_router
    contracts_router._attempts.clear()


def mk_user(db, role, email, name, phone):
    u = User(full_name=name, email=email, phone_number=phone, hashed_password=hash_password(PW), role=role)
    db.add(u)
    db.flush()
    return u


def mk_pharmacist(db, email="ph@example.com", name="Ada Obi", status="pending"):
    ph = Pharmacy(name="Ph " + email, city="Otukpo")
    db.add(ph)
    db.flush()
    u = mk_user(db, "pharmacist", email, name, "0802" + str(abs(hash(email)))[:7])
    db.add(PharmacistProfile(
        user_id=u.id, pcn_number="PCN" + email, license_number="L" + email, license_expiry_date=date(2030, 1, 1),
        professional_document="d", government_id_type="NIN", government_id_number="n", government_id_document="d",
        pharmacy_id=ph.id, professional_position="Pharmacist", emergency_contact_name="e",
        emergency_contact_relationship="r", emergency_contact_phone="1", verification_status=status))
    db.commit()
    return u


def mk_courier(db, email="rider@example.com", name="Emeka Eze", status="pending"):
    u = mk_user(db, "courier", email, name, "0803" + str(abs(hash(email)))[:7])
    db.add(CourierProfile(
        user_id=u.id, government_id_type="NIN", government_id_number="n", government_id_document="d",
        profile_document="d", vehicle_type="bike", vehicle_registration_number="v",
        driver_license_number="DL" + email, driver_license_expiry_date=date(2030, 1, 1),
        driver_license_document="d", delivery_coverage_area="Otukpo", emergency_contact_name="e",
        emergency_contact_relationship="r", emergency_contact_phone="1", verification_status=status))
    db.commit()
    return u


def hdr(client, email):
    r = client.post("/users/login", json={"email": email, "password": PW})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def admin(client, db):
    mk_user(db, "admin", "boss@example.com", "Boss Admin", "08090000001")
    db.commit()
    return hdr(client, "boss@example.com")


def new_contract(client, h, role="pharmacist", activate=True, text=TEXT):
    r = client.post("/admin/contracts", headers=h, json={"role": role, "text": text, "activate": activate})
    assert r.status_code == 201, r.text
    return r.json()


def sign(client, h, cid, name="Ada Obi", agree=True):
    return client.post(f"/contracts/{cid}/sign", headers=h, json={"signed_name": name, "agree": agree})


# ---------- versions ----------

def test_versions_one_active_and_text_frozen(client, db):
    ah = admin(client, db)
    v1 = new_contract(client, ah)
    v2 = new_contract(client, ah, activate=False)
    assert (v1["version"], v2["version"]) == (1, 2)
    assert v1["active"] and not v2["active"]
    assert client.post(f"/admin/contracts/{v2['id']}/activate", headers=ah).json()["active"] is True
    rows = {c["version"]: c["active"] for c in client.get("/admin/contracts?role=pharmacist", headers=ah).json()}
    assert rows == {1: False, 2: True}
    # per-role: a courier version does not disturb pharmacist
    new_contract(client, ah, role="courier")
    assert sum(c["active"] for c in client.get("/admin/contracts", headers=ah).json()) == 2
    # the text of a version can never change, and versions cannot be deleted
    row = db.get(Contract, v2["id"])
    row.text = "changed"
    with pytest.raises(ValueError):
        db.commit()
    db.rollback()
    db.delete(db.get(Contract, v1["id"]))
    with pytest.raises(ValueError):
        db.commit()
    db.rollback()


def test_contract_text_stores_hash_and_validates_length(client, db):
    ah = admin(client, db)
    v = new_contract(client, ah)
    import hashlib
    assert v["text_sha256"] == hashlib.sha256(TEXT.encode()).hexdigest()
    for bad in ("too short", "x" * (config.CONTRACT_MAX_CHARS + 1), TEXT + "\x00"):
        r = client.post("/admin/contracts", headers=ah, json={"role": "pharmacist", "text": bad})
        assert r.status_code == 422
    assert client.post("/admin/contracts", headers=ah, json={"role": "patient", "text": TEXT}).status_code == 422


def test_only_admin_manages_contracts(client, db):
    mk_pharmacist(db)
    ph = hdr(client, "ph@example.com")
    assert client.post("/admin/contracts", headers=ph, json={"role": "pharmacist", "text": TEXT}).status_code == 403
    assert client.get("/admin/contracts", headers=ph).status_code == 403
    assert client.post("/admin/contracts/1/activate", headers=ph).status_code == 403
    assert client.get("/admin/users/1/contract-signature", headers=ph).status_code == 403
    assert client.post("/admin/contracts", json={"role": "pharmacist", "text": TEXT}).status_code == 401


def test_draft_cannot_be_activated_in_production(client, db, monkeypatch):
    ah = admin(client, db)
    draft = "DRAFT, NOT FOR SIGNING. " + TEXT
    monkeypatch.setattr(config, "APP_ENV", "production")
    r = client.post("/admin/contracts", headers=ah, json={"role": "pharmacist", "text": draft, "activate": True})
    assert r.status_code == 409
    v = new_contract(client, ah, activate=False, text=draft)
    assert client.post(f"/admin/contracts/{v['id']}/activate", headers=ah).status_code == 409
    monkeypatch.setattr(config, "APP_ENV", "staging")
    assert client.post(f"/admin/contracts/{v['id']}/activate", headers=ah).status_code == 200


# ---------- reading ----------

def test_current_contract_is_role_scoped(client, db):
    ah = admin(client, db)
    mk_pharmacist(db)
    mk_courier(db)
    ph, rider = hdr(client, "ph@example.com"), hdr(client, "rider@example.com")
    assert client.get("/contracts/current?role=pharmacist", headers=ph).status_code == 404  # none yet
    v = new_contract(client, ah)
    body = client.get("/contracts/current?role=pharmacist", headers=ph).json()
    assert body == {"contract_id": v["id"], "version": 1, "text": TEXT}
    assert client.get("/contracts/current?role=pharmacist", headers=rider).status_code == 403
    assert client.get("/contracts/current?role=nonsense", headers=ph).status_code == 422
    assert client.get("/contracts/current?role=pharmacist").status_code == 401


# ---------- signing ----------

def test_sign_records_evidence_and_updates_me(client, db, storage):
    ah = admin(client, db)
    u = mk_pharmacist(db)
    h = hdr(client, "ph@example.com")
    v = new_contract(client, ah)
    assert client.get("/users/me", headers=h).json()["contract_signed"] is False
    r = client.post(f"/contracts/{v['id']}/sign", headers={**h, "X-Forwarded-For": "1.1.1.1, 203.0.113.7",
                    "User-Agent": "TestApp/1.0"}, json={"signed_name": "  ada   OBI ", "agree": True})
    assert r.status_code == 200 and r.json()["version"] == 1 and r.json()["signed_at"]
    sig = db.query(ContractSignature).one()
    assert sig.user_id == u.id and sig.method == "electronic"
    assert sig.text_sha256 == v["text_sha256"] and sig.ip == "203.0.113.7" and sig.user_agent == "TestApp/1.0"
    assert sig.document_reference.startswith("docs/") and sig.document_reference.endswith(".pdf")
    pdf, ctype = storage.files[sig.document_reference]
    assert pdf.startswith(b"%PDF-") and ctype == "application/pdf" and v["text_sha256"].encode() in pdf
    assert client.get("/users/me", headers=h).json()["contract_signed"] is True
    # signed copies are admin-only like every docs/ upload
    assert client.get("/" + "uploads/" + sig.document_reference, headers=h).status_code == 403


def test_sign_refusals(client, db):
    ah = admin(client, db)
    mk_pharmacist(db)
    mk_pharmacist(db, email="other@example.com", name="Other Person")
    mk_courier(db)
    h = hdr(client, "ph@example.com")
    v1 = new_contract(client, ah)
    rv = new_contract(client, ah, role="courier")
    assert sign(client, h, v1["id"], name="Someone Else").status_code == 422
    assert sign(client, h, v1["id"], agree=False).status_code == 422
    assert sign(client, h, rv["id"]).status_code == 404            # other role's contract
    assert sign(client, h, 9999).status_code == 404
    v2 = new_contract(client, ah)                                   # v1 is no longer current
    assert sign(client, h, v1["id"]).status_code == 409
    assert sign(client, h, v2["id"]).status_code == 200
    assert sign(client, h, v2["id"]).status_code == 409             # already signed
    assert db.query(ContractSignature).count() == 1
    assert client.post("/contracts/1/sign", json={"signed_name": "Ada Obi", "agree": True}).status_code == 401


def test_patient_and_verified_partner_cannot_sign(client, db):
    ah = admin(client, db)
    mk_user(db, "patient", "pat@example.com", "Pat Ient", "08011112222")
    mk_pharmacist(db, status="verified")
    db.commit()
    v = new_contract(client, ah)
    assert sign(client, hdr(client, "pat@example.com"), v["id"], name="Pat Ient").status_code == 403
    assert sign(client, hdr(client, "ph@example.com"), v["id"]).status_code == 409


def test_sign_is_rate_limited(client, db):
    ah = admin(client, db)
    mk_pharmacist(db)
    h = hdr(client, "ph@example.com")
    v = new_contract(client, ah)
    codes = [sign(client, h, v["id"], name="Wrong Name").status_code for _ in range(12)]
    assert codes[:10] == [422] * 10 and codes[10:] == [429, 429]


def test_draft_cannot_be_signed_in_production(client, db, monkeypatch):
    ah = admin(client, db)
    mk_pharmacist(db)
    monkeypatch.setattr(config, "APP_ENV", "staging")
    v = new_contract(client, ah, text="DRAFT, NOT FOR SIGNING. " + TEXT)
    monkeypatch.setattr(config, "APP_ENV", "production")
    assert sign(client, hdr(client, "ph@example.com"), v["id"]).status_code == 409
    monkeypatch.setattr(config, "APP_ENV", "staging")
    assert sign(client, hdr(client, "ph@example.com"), v["id"]).status_code == 200


def test_signatures_are_append_only(client, db):
    ah = admin(client, db)
    mk_pharmacist(db)
    v = new_contract(client, ah)
    assert sign(client, hdr(client, "ph@example.com"), v["id"]).status_code == 200
    sig = db.query(ContractSignature).one()
    sig.signed_name = "Forged"
    with pytest.raises(ValueError):
        db.commit()
    db.rollback()
    db.delete(db.query(ContractSignature).one())
    with pytest.raises(ValueError):
        db.commit()
    db.rollback()
    assert db.query(ContractSignature).one().signed_name == "Ada Obi"


# ---------- approval gate ----------

@pytest.mark.parametrize("role,maker,email,name", [
    ("pharmacists", mk_pharmacist, "ph@example.com", "Ada Obi"),
    ("couriers", mk_courier, "rider@example.com", "Emeka Eze"),
])
def test_approval_needs_signed_active_contract(client, db, role, maker, email, name):
    ah = admin(client, db)
    u = maker(db)
    url = f"/admin/verifications/{role}/{u.id}/approve"
    kind = "pharmacist" if role == "pharmacists" else "courier"
    r = client.post(url, headers=ah)
    assert r.status_code == 409 and r.json()["detail"] == "No active contract for this role"
    v = new_contract(client, ah, role=kind)
    r = client.post(url, headers=ah)
    assert r.status_code == 409 and r.json()["detail"] == "Contract not signed"
    detail = client.get(f"/admin/verifications/{role}/{u.id}", headers=ah).json()
    assert detail["verification_status"] == "pending" and detail["contract"]["signed"] is False
    assert sign(client, hdr(client, email), v["id"], name=name).status_code == 200
    detail = client.get(f"/admin/verifications/{role}/{u.id}", headers=ah).json()
    assert detail["contract"]["signed"] is True and detail["contract"]["method"] == "electronic"
    assert client.post(url, headers=ah).status_code == 200
    assert client.get(f"/admin/verifications/{role}/{u.id}", headers=ah).json()["verification_status"] == "verified"


def test_reject_is_never_blocked_and_gate_off_works(client, db, monkeypatch):
    ah = admin(client, db)
    a = mk_pharmacist(db)
    b = mk_pharmacist(db, email="b@example.com", name="Bee Okoro")
    r = client.post(f"/admin/verifications/pharmacists/{a.id}/reject", headers=ah, json={"rejection_reason": "Licence unreadable"})
    assert r.status_code == 200
    monkeypatch.setattr(config, "PARTNER_CONTRACT_REQUIRED", False)
    assert client.post(f"/admin/verifications/pharmacists/{b.id}/approve", headers=ah).status_code == 200


def test_new_version_means_pending_partner_must_sign_again(client, db):
    ah = admin(client, db)
    u = mk_pharmacist(db)
    h = hdr(client, "ph@example.com")
    v1 = new_contract(client, ah)
    assert sign(client, h, v1["id"]).status_code == 200
    new_contract(client, ah)  # v2 becomes active
    assert client.get("/users/me", headers=h).json()["contract_signed"] is False
    r = client.post(f"/admin/verifications/pharmacists/{u.id}/approve", headers=ah)
    assert r.status_code == 409 and r.json()["detail"] == "Contract not signed"


def test_existing_verified_partners_are_untouched_by_new_version(client, db):
    ah = admin(client, db)
    mk_pharmacist(db, status="verified")
    new_contract(client, ah)
    assert client.get("/users/me", headers=hdr(client, "ph@example.com")).json()["verification_status"] == "verified"


# ---------- paper signature ----------

def test_paper_signature_flow(client, db, storage):
    ah = admin(client, db)
    u = mk_courier(db)
    v = new_contract(client, ah, role="courier")
    ref = f"docs/{secrets.token_hex(16)}.jpg"
    body = {"contract_id": v["id"], "signed_name": "emeka eze", "document_reference": ref}
    url = f"/admin/users/{u.id}/contract-signature"
    assert client.post(url, headers=ah, json=body).status_code == 422           # scan not uploaded yet
    storage.files[ref] = (b"\xff\xd8\xffscan", "image/jpeg")
    assert client.post(url, headers=ah, json={**body, "document_reference": "mock-upload://x"}).status_code == 422
    assert client.post(url, headers=ah, json={**body, "document_reference": "avatars/" + "a" * 32 + ".png"}).status_code == 422
    assert client.post(url, headers=ah, json={**body, "signed_name": "Wrong Name"}).status_code == 422
    r = client.post(url, headers=ah, json=body)
    assert r.status_code == 201 and r.json()["signed"] and r.json()["method"] == "paper"
    assert r.json()["document_reference"] == ref
    assert client.post(url, headers=ah, json=body).status_code == 409
    assert client.get(url, headers=ah).json()["signed"] is True
    assert client.post(f"/admin/verifications/couriers/{u.id}/approve", headers=ah).status_code == 200
    sig = db.query(ContractSignature).one()
    assert sig.method == "paper" and sig.recorded_by is not None
    actions = [a.action for a in db.query(AdminAuditLog).all()]
    assert "contract.create" in actions and "contract.paper_signature" in actions


def test_paper_signature_rules(client, db, storage):
    ah = admin(client, db)
    ph = mk_pharmacist(db)
    pat = mk_user(db, "patient", "pat@example.com", "Pat Ient", "08011113333")
    db.commit()
    v = new_contract(client, ah)
    ref = f"docs/{secrets.token_hex(16)}.pdf"
    storage.files[ref] = (b"%PDF-1.4", "application/pdf")
    body = {"contract_id": v["id"], "signed_name": "Ada Obi", "document_reference": ref}
    assert client.post(f"/admin/users/{pat.id}/contract-signature", headers=ah, json=body).status_code == 404
    assert client.post("/admin/users/9999/contract-signature", headers=ah, json=body).status_code == 404
    assert client.post(f"/admin/users/{ph.id}/contract-signature", headers=hdr(client, "ph@example.com"), json=body).status_code == 403
    assert client.post(f"/admin/users/{ph.id}/contract-signature", headers=ah, json={**body, "contract_id": 9999}).status_code == 404


def test_audit_entries_for_contract_changes(client, db):
    ah = admin(client, db)
    v1 = new_contract(client, ah)
    v2 = new_contract(client, ah, activate=False)
    client.post(f"/admin/contracts/{v2['id']}/activate", headers=ah)
    log = db.query(AdminAuditLog).filter(AdminAuditLog.action.like("contract.%")).all()
    assert sorted(e.action for e in log) == ["contract.activate", "contract.create", "contract.create"]
    assert all(TEXT[:30] not in (e.details or "") for e in log)  # the text itself is never logged
    assert v1["id"] != v2["id"]


# ---------- pdf writer ----------

def test_pdf_writer_escapes_and_paginates():
    nasty = "Pay (now) \\ ) ( 5000 ₦ “quoted” 中文\n" + ("line of text " * 400)
    pdf = render_contract_pdf("Title (x)", nasty, ["Signed by: A (B)"])
    assert pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF")
    assert pdf.count(b"/Type /Page ") >= 2
    assert b"Pay \\(now\\) \\\\ \\) \\(" in pdf
    assert "中".encode() not in pdf
