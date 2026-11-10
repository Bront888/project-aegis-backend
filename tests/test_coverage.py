"""Service areas (contract update #8): coverage endpoints, checkout rule, catalog town filter."""
from datetime import date

import pytest

from app import config, ratelimit
from app.models import (
    AdminAuditLog, CourierProfile, Medicine, Order, PharmacistProfile, Pharmacy,
    PharmacyInventory, PharmacyServiceArea, User,
)
from app.security import create_access_token, hash_password
from app.towns import NOT_COVERED, clean_display_name, normalize_town

ADDRESS = "12 Hospital Road, Otukpo, Benue"


def h(user):
    return {"Authorization": f"Bearer {create_access_token({'sub': user.email, 'role': user.role})}"}


def mk_user(db, role, email, **kw):
    u = User(full_name=role.title() + " Person", email=email, phone_number=email,
             hashed_password=hash_password("x"), role=role, **kw)
    db.add(u)
    db.commit()
    return u


def mk_pharmacist(db, pharmacy, email="ph@x.com"):
    u = mk_user(db, "pharmacist", email, pharmacy_id=pharmacy.id)
    db.add(PharmacistProfile(
        user_id=u.id, pcn_number=email + "p", license_number=email + "l", license_expiry_date=date(2030, 1, 1),
        professional_document="d", government_id_type="NIN", government_id_number="1",
        government_id_document="d", pharmacy_id=pharmacy.id, professional_position="P",
        emergency_contact_name="e", emergency_contact_relationship="r", emergency_contact_phone="p",
        verification_status="verified"))
    db.commit()
    return u


def mk_courier(db, email="co@x.com"):
    u = mk_user(db, "courier", email)
    db.add(CourierProfile(
        user_id=u.id, government_id_type="NIN", government_id_number="1", government_id_document="d",
        profile_document="d", vehicle_type="bike", vehicle_registration_number="v",
        driver_license_number=email + "dl", driver_license_expiry_date=date(2030, 1, 1),
        driver_license_document="d", delivery_coverage_area="Otukpo", emergency_contact_name="e",
        emergency_contact_relationship="r", emergency_contact_phone="p", verification_status="verified"))
    db.commit()
    return u


def area(db, pharmacy, display):
    db.add(PharmacyServiceArea(pharmacy_id=pharmacy.id, town=normalize_town(display), display_name=display))
    db.commit()


@pytest.fixture
def w(db):
    a = Pharmacy(name="Alpha", city="Otukpo")
    b = Pharmacy(name="Beta", city="Makurdi")
    hidden = Pharmacy(name="Empty", city="Jos")
    db.add_all([a, b, hidden])
    db.commit()
    med = Medicine(name="Vitamin C", strength="500mg", dosage_form="Tablet",
                   requires_prescription=False, category="Vitamins")
    db.add(med)
    db.commit()
    db.add_all([
        PharmacyInventory(pharmacy_id=a.id, medicine_id=med.id, price_kobo=150000, stock_quantity=50, is_available=True),
        PharmacyInventory(pharmacy_id=b.id, medicine_id=med.id, price_kobo=120000, stock_quantity=50, is_available=True),
        PharmacyInventory(pharmacy_id=hidden.id, medicine_id=med.id, price_kobo=100000, stock_quantity=0, is_available=True),
    ])
    db.commit()
    area(db, a, "Otukpo")
    area(db, b, "Makurdi")
    area(db, hidden, "Jos")
    patient = mk_user(db, "patient", "pat@x.com")
    admin = mk_user(db, "admin", "admin@x.com")
    return dict(a=a, b=b, hidden=hidden, med=med, patient=patient, admin=admin)


def checkout(client, w, town=..., pharmacy=None, qty=2):
    body = {"pharmacy_id": (pharmacy or w["a"]).id, "delivery_address": ADDRESS,
            "items": [{"medicine_id": w["med"].id, "quantity": qty}]}
    if town is not ...:
        body["delivery_town"] = town
    return client.post("/orders/checkout", headers=h(w["patient"]), json=body)


# ---------- normalisation ----------

def test_normalisation_rules():
    assert normalize_town("  OTUKPO  ") == normalize_town("otukpo") == "otukpo"
    assert normalize_town("Port   Harcourt") == "port harcourt"
    assert normalize_town("Ｏｔｕｋｐｏ") == "otukpo"  # full-width folds under NFKC
    assert clean_display_name("Ọ̀yọ́") is not None  # Latin with accents is fine
    assert clean_display_name("Оtukpo") is None   # Cyrillic O look-alike refused
    assert clean_display_name("Otukpo; DROP TABLE") is None
    assert clean_display_name("O") is None and clean_display_name("x" * 81) is None
    assert clean_display_name("123") is None


# ---------- public endpoints ----------

def test_towns_lists_names_only_for_buyable_pharmacies(client, w):
    body = client.get("/coverage/towns").json()
    # #10 adds id, lga and state (None for #8 free-text rows while REQUIRE_TOWN_IDS is off)
    assert [(t["town"], t["display_name"], t["id"]) for t in body] == [("makurdi", "Makurdi", None), ("otukpo", "Otukpo", None)]
    # nothing else (no counts, no pharmacy names) and Jos is hidden: nothing in stock there
    assert all(set(t) == {"id", "town", "display_name", "lga", "state"} for t in body)


def test_check(client, w):
    assert client.get("/coverage/check?town=otukpo").json() == {"covered": True}
    assert client.get("/coverage/check?town=%20OTUKPO%20").json() == {"covered": True}
    assert client.get("/coverage/check?town=Jos").json() == {"covered": False}
    assert client.get("/coverage/check?town=Lagos").json() == {"covered": False}
    assert client.get("/coverage/check").json() == {"covered": False}
    for nasty in ["' OR 1=1 --", "%' OR '%'='", "x" * 5000, "Оtukpo", "otukpo\x00"]:
        r = client.get("/coverage/check", params={"town": nasty})
        assert r.status_code == 200 and r.json() == {"covered": False}
        assert nasty[:20] not in r.text


def test_public_reads_are_rate_limited(client, w, monkeypatch):
    monkeypatch.setattr(config, "PUBLIC_READS_PER_MINUTE", 3)
    ratelimit.reset()
    codes = [client.get("/coverage/towns").status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    assert client.get("/catalog/medicines").status_code == 429  # shared budget per IP


# ---------- checkout rule ----------

def test_covered_town_accepted_and_frozen_as_display_name(client, w, db):
    r = checkout(client, w, town="  otukpo ")
    assert r.status_code == 201, r.text
    assert r.json()["delivery_town"] == "Otukpo"


def test_uncovered_town_refused_with_fixed_text(client, w):
    for town in ["Lagos", "Makurdi", "' OR 1=1 --", "x" * 500, "Оtukpo", ""]:
        r = checkout(client, w, town=town)
        assert r.status_code == 422
        assert r.json() == {"detail": NOT_COVERED}


def test_other_pharmacys_town_does_not_count(client, w):
    # Makurdi is served by Beta only, so ordering from Alpha with Makurdi fails ...
    assert checkout(client, w, town="Makurdi", pharmacy=w["a"]).status_code == 422
    # ... and works from Beta.
    assert checkout(client, w, town="Makurdi", pharmacy=w["b"]).status_code == 201


def test_flag_off_accepts_missing_town(client, w, monkeypatch):
    monkeypatch.setattr(config, "REQUIRE_DELIVERY_TOWN", False)
    r = checkout(client, w)
    assert r.status_code == 201 and r.json()["delivery_town"] is None


def test_flag_on_refuses_missing_town(client, w, monkeypatch):
    monkeypatch.setattr(config, "REQUIRE_DELIVERY_TOWN", True)
    r = checkout(client, w)
    assert r.status_code == 422 and r.json() == {"detail": NOT_COVERED}


def test_production_settings_require_town(monkeypatch):
    import importlib
    import app.config as cfg
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("TOTP_ENCRYPTION_KEY", "kX0D1wC1n2pQ8Q7bqGcI1xM1sT6m9tYp0vV3Kc4bL2Y=")
    monkeypatch.delenv("REQUIRE_DELIVERY_TOWN", raising=False)
    try:
        try:
            fresh = importlib.reload(cfg)
            assert fresh.REQUIRE_DELIVERY_TOWN is True
        except RuntimeError as exc:  # another production guard fired first; check ours directly
            assert "REQUIRE_DELIVERY_TOWN" not in str(exc)
        monkeypatch.setenv("REQUIRE_DELIVERY_TOWN", "false")
        with pytest.raises(RuntimeError):
            importlib.reload(cfg)
    finally:
        monkeypatch.setenv("APP_ENV", "test")
        monkeypatch.delenv("TOTP_ENCRYPTION_KEY", raising=False)
        monkeypatch.delenv("REQUIRE_DELIVERY_TOWN", raising=False)
        importlib.reload(cfg)


def test_changing_coverage_never_changes_existing_order(client, w, db):
    order_id = checkout(client, w, town="Otukpo").json()["id"]
    r = client.put(f"/admin/pharmacies/{w['a'].id}/service-areas", headers=h(w["admin"]), json={"towns": ["Ugbokolo"]})
    assert r.status_code == 200
    db.expire_all()
    assert db.get(Order, order_id).delivery_town == "Otukpo"
    assert checkout(client, w, town="Otukpo").status_code == 422
    assert checkout(client, w, town="ugbokolo").status_code == 201


def test_who_sees_delivery_town(client, w, db):
    ph = mk_pharmacist(db, w["a"])
    other_ph = mk_pharmacist(db, w["b"], email="ph2@x.com")
    courier = mk_courier(db)
    other_courier = mk_courier(db, email="co2@x.com")
    oid = checkout(client, w, town="Otukpo").json()["id"]
    order = db.get(Order, oid)
    order.courier_id = courier.id
    db.commit()
    seen = lambda u: client.get(f"/orders/{oid}", headers=h(u))
    assert seen(w["patient"]).json()["delivery_town"] == "Otukpo"
    body = seen(ph).json()
    assert body["delivery_town"] == "Otukpo" and body.get("delivery_address") is None
    assert seen(courier).json()["delivery_town"] == "Otukpo"
    for outsider in (other_ph, other_courier):
        r = seen(outsider)
        assert r.status_code in (403, 404) or r.json().get("delivery_town") is None
    assert client.get(f"/admin/orders/{oid}", headers=h(w["admin"])).json()["delivery_town"] == "Otukpo"


# ---------- catalog town filter ----------

def test_catalog_town_filter(client, w):
    all_items = client.get("/catalog/medicines").json()
    assert all_items["items"][0]["pharmacies_available"] == 2
    otukpo = client.get("/catalog/medicines?town=OTUKPO").json()
    assert otukpo["items"][0]["pharmacies_available"] == 1 and otukpo["items"][0]["from_price_kobo"] == 150000
    assert client.get("/catalog/medicines?town=Lagos").json() == {"items": [], "total": 0}
    detail = client.get(f"/catalog/medicines/{w['med'].id}?town=makurdi").json()
    assert [o["pharmacy_name"] for o in detail["offers"]] == ["Beta"]
    assert client.get(f"/catalog/medicines/{w['med'].id}?town=Nowhere").json()["offers"] == []


# ---------- admin editing ----------

def test_admin_edits_areas_with_audit(client, w, db):
    url = f"/admin/pharmacies/{w['a'].id}/service-areas"
    ah = h(w["admin"])
    assert names(client.get(url, headers=ah).json()) == ["Otukpo"]
    r = client.put(url, headers=ah, json={"towns": ["Otukpo", " otukpo ", "Adoka", "Ugbokolo"]})
    assert r.status_code == 200 and names(r.json()) == ["Adoka", "Otukpo", "Ugbokolo"]
    entry = db.query(AdminAuditLog).filter(AdminAuditLog.action == "pharmacy.service_areas.update").one()
    assert "Otukpo" in entry.details and "Adoka" in entry.details and entry.target_id == w["a"].id
    assert client.get("/admin/pharmacies/9999/service-areas", headers=ah).status_code == 404


def test_admin_edit_validation_never_echoes(client, w):
    url = f"/admin/pharmacies/{w['a'].id}/service-areas"
    ah = h(w["admin"])
    for bad in ["<script>alert(1)</script>", "Оtukpo", "x", "y" * 81, "Robert'); DROP TABLE orders;--"]:
        r = client.put(url, headers=ah, json={"towns": ["Otukpo", bad]})
        assert r.status_code == 422
        assert r.json()["detail"].startswith("Town 2:") and bad[:10] not in r.text
    r = client.put(url, headers=ah, json={"towns": [f"Town {i}" for i in range(21)]})
    assert r.status_code == 422
    assert names(client.get(url, headers=ah).json()) == ["Otukpo"]  # unchanged after failures


def test_only_admins_edit_areas(client, w, db):
    ph = mk_pharmacist(db, w["a"])
    url = f"/admin/pharmacies/{w['a'].id}/service-areas"
    for user in (ph, w["patient"]):
        assert client.put(url, headers=h(user), json={"towns": ["Lagos"]}).status_code == 403
        assert client.get(url, headers=h(user)).status_code == 403
    assert client.put(url, json={"towns": ["Lagos"]}).status_code == 401
    assert client.get("/coverage/check?town=Lagos").json() == {"covered": False}


def test_new_pharmacy_serves_its_city(client, w, db):
    r = client.post("/pharmacies", headers=h(w["admin"]), json={"name": "Gamma", "city": "Otukpo"})
    assert r.status_code == 201
    pid = r.json()["id"]
    assert names(client.get(f"/admin/pharmacies/{pid}/service-areas", headers=h(w["admin"])).json()) == ["Otukpo"]


def names(body):
    return [t["name"] for t in body["towns"]]
