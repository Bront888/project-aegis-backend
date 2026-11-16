from datetime import date

import pytest

from app.models import (
    Medicine,
    MedicineAudit,
    PharmacistProfile,
    Pharmacy,
    PharmacyInventory,
    User,
)
from app.security import create_access_token, hash_password


def _h(user):
    return {"Authorization": f"Bearer {create_access_token({'sub': user.email, 'role': user.role})}"}


def _user(db, role, email, **kw):
    u = User(full_name=role, email=email, phone_number=email, hashed_password=hash_password("x"),
             role=role, **kw)
    db.add(u)
    db.commit()
    return u


def _pharmacist(db, pharmacy, status="verified", email="ph@x.com"):
    u = _user(db, "pharmacist", email, pharmacy_id=pharmacy.id)
    db.add(PharmacistProfile(
        user_id=u.id, pcn_number=email + "p", license_number=email + "l",
        license_expiry_date=date(2030, 1, 1), professional_document="d",
        government_id_type="NIN", government_id_number="1", government_id_document="d",
        pharmacy_id=pharmacy.id, professional_position="P", emergency_contact_name="e",
        emergency_contact_relationship="r", emergency_contact_phone="p",
        verification_status=status))
    db.commit()
    return u


@pytest.fixture
def world(db):
    a = Pharmacy(name="Alpha", city="Lagos")
    b = Pharmacy(name="Beta", city="Abuja")
    db.add_all([a, b])
    db.commit()
    return {
        "a": a, "b": b,
        "ph_a": _pharmacist(db, a, email="pha@x.com"),
        "ph_b": _pharmacist(db, b, email="phb@x.com"),
        "admin": _user(db, "admin", "admin@x.com"),
        "patient": _user(db, "patient", "pat@x.com"),
    }


def _med(db, name="Paracetamol", strength="500mg", form="Tablet", rx=False, active=True):
    m = Medicine(name=name, strength=strength, dosage_form=form, requires_prescription=rx,
                 is_active=active, category="Pain")
    db.add(m)
    db.commit()
    return m


def _stock(db, pharmacy, med, price=50000, qty=10, available=True):
    inv = PharmacyInventory(pharmacy_id=pharmacy.id, medicine_id=med.id, price_kobo=price,
                            stock_quantity=qty, is_available=available)
    db.add(inv)
    db.commit()
    return inv


# ---- public catalog ----

def test_public_catalog_hides_unpurchasable_items(client, db, world):
    ok = _med(db, "Visible")
    inactive = _med(db, "Inactive", active=False)
    out = _med(db, "NoStock")
    off = _med(db, "Off")
    for m, kw in [(ok, {}), (inactive, {}), (out, {"qty": 0}), (off, {"available": False})]:
        _stock(db, world["a"], m, **kw)
    body = client.get("/catalog/medicines").json()
    assert [i["name"] for i in body["items"]] == ["Visible"]
    assert client.get(f"/catalog/medicines/{inactive.id}").status_code == 404
    names = [i["name"] for i in client.get(f"/pharmacies/{world['a'].id}/catalog").json()["items"]]
    assert names == ["Visible"]


def test_public_catalog_needs_no_auth_and_exposes_no_pharmacy_secrets(client, db, world):
    m = _med(db)
    _stock(db, world["a"], m)
    detail = client.get(f"/catalog/medicines/{m.id}").json()
    assert set(detail["offers"][0]) == {
        "pharmacy_id", "pharmacy_name", "city", "price_kobo", "stock_quantity",
        "is_open"}  # open/closed added 16 Nov (public by design)


def test_from_price_is_cheapest_and_counts_pharmacies(client, db, world):
    m = _med(db)
    _stock(db, world["a"], m, price=70000)
    _stock(db, world["b"], m, price=50000)
    item = client.get("/catalog/medicines").json()["items"][0]
    assert item["from_price_kobo"] == 50000 and item["pharmacies_available"] == 2


def test_search_escapes_like_wildcards(client, db, world):
    for name in ["Aspirin", "100%Pure", "Under_score"]:
        _stock(db, world["a"], _med(db, name))
    for term, expected in [("%", ["100%Pure"]), ("_", ["Under_score"])]:
        got = [i["name"] for i in client.get("/catalog/medicines", params={"search": term}).json()["items"]]
        assert got == expected


def test_search_and_paging_limits_enforced(client, world):
    assert client.get("/catalog/medicines", params={"search": "x" * 81}).status_code == 422
    assert client.get("/catalog/medicines", params={"limit": 51}).status_code == 422
    assert client.get("/catalog/medicines", params={"offset": 10_001}).status_code == 422


def test_unknown_pharmacy_catalog_404(client):
    assert client.get("/pharmacies/9999/catalog").status_code == 404


# ---- pharmacist inventory ----

def test_inventory_requires_verified_pharmacist(client, db, world):
    m = _med(db)
    pending = _pharmacist(db, world["a"], status="pending", email="pend@x.com")
    assert client.get("/pharmacist/inventory").status_code == 401
    for user in (world["patient"], world["admin"], pending):
        assert client.get("/pharmacist/inventory", headers=_h(user)).status_code == 403
        r = client.put(f"/pharmacist/inventory/{m.id}", headers=_h(user),
                       json={"price_kobo": 100, "stock_quantity": 1})
        assert r.status_code == 403


def test_inventory_is_scoped_to_own_pharmacy(client, db, world):
    m = _med(db)
    _stock(db, world["b"], m, price=99900, qty=5)
    r = client.put(f"/pharmacist/inventory/{m.id}", headers=_h(world["ph_a"]),
                   json={"price_kobo": 40000, "stock_quantity": 3})
    assert r.status_code == 200
    # Pharmacy B's row is untouched
    other = db.query(PharmacyInventory).filter_by(pharmacy_id=world["b"].id).one()
    assert other.price_kobo == 99900 and other.stock_quantity == 5
    # A cannot see or delete B's row
    assert [i["medicine_id"] for i in client.get("/pharmacist/inventory", headers=_h(world["ph_a"])).json()] == [m.id]
    assert client.delete(f"/pharmacist/inventory/{m.id}", headers=_h(world["ph_b"])).status_code == 204
    assert client.delete(f"/pharmacist/inventory/{m.id}", headers=_h(world["ph_b"])).status_code == 404
    assert db.query(PharmacyInventory).filter_by(pharmacy_id=world["a"].id).count() == 1


def test_client_cannot_choose_pharmacy(client, db, world):
    m = _med(db)
    client.put(f"/pharmacist/inventory/{m.id}", headers=_h(world["ph_a"]),
               json={"price_kobo": 100, "stock_quantity": 1, "pharmacy_id": world["b"].id})
    assert db.query(PharmacyInventory).filter_by(pharmacy_id=world["b"].id).count() == 0


@pytest.mark.parametrize("payload", [
    {"price_kobo": 0, "stock_quantity": 1},
    {"price_kobo": -5, "stock_quantity": 1},
    {"price_kobo": 100_000_001, "stock_quantity": 1},
    {"price_kobo": 100, "stock_quantity": -1},
    {"price_kobo": 100, "stock_quantity": 100_001},
    {"price_kobo": 12.5, "stock_quantity": 1},
])
def test_inventory_rejects_bad_numbers(client, db, world, payload):
    m = _med(db)
    r = client.put(f"/pharmacist/inventory/{m.id}", headers=_h(world["ph_a"]), json=payload)
    assert r.status_code == 422


def test_inventory_unknown_or_inactive_medicine_404(client, db, world):
    inactive = _med(db, "Old", active=False)
    for mid in (9999, inactive.id):
        r = client.put(f"/pharmacist/inventory/{mid}", headers=_h(world["ph_a"]),
                       json={"price_kobo": 100, "stock_quantity": 1})
        assert r.status_code == 404


# ---- admin medicines ----

def test_admin_medicine_endpoints_are_admin_only(client, db, world):
    m = _med(db)
    body = {"name": "Newdrug"}
    for user in (world["patient"], world["ph_a"]):
        h = _h(user)
        assert client.get("/admin/medicines", headers=h).status_code == 403
        assert client.post("/admin/medicines", headers=h, json=body).status_code == 403
        assert client.put(f"/admin/medicines/{m.id}", headers=h, json={"name": "Hack"}).status_code == 403
        assert client.post("/admin/medicines/import", headers=h,
                           files={"file": ("m.csv", b"name\nX\n")}).status_code == 403
    assert client.post("/admin/medicines", json=body).status_code == 401


def test_prescription_defaults_to_required(client, world):
    r = client.post("/admin/medicines", headers=_h(world["admin"]), json={"name": "Amoxicillin"})
    assert r.status_code == 201 and r.json()["requires_prescription"] is True


def test_creating_otc_medicine_is_audited(client, db, world):
    r = client.post("/admin/medicines", headers=_h(world["admin"]),
                    json={"name": "Vitamin C", "requires_prescription": False})
    audit = db.query(MedicineAudit).filter_by(medicine_id=r.json()["id"]).one()
    assert audit.field == "requires_prescription" and audit.new_value == "False"
    assert audit.changed_by == world["admin"].id


def test_changing_prescription_flag_or_active_is_audited(client, db, world):
    m = _med(db, rx=True)
    h = _h(world["admin"])
    assert client.put(f"/admin/medicines/{m.id}", headers=h,
                      json={"requires_prescription": False}).status_code == 200
    assert client.put(f"/admin/medicines/{m.id}", headers=h, json={"is_active": False}).status_code == 200
    fields = sorted(a.field for a in db.query(MedicineAudit).filter_by(medicine_id=m.id))
    assert fields == ["is_active", "requires_prescription"]
    # no-op change writes no audit row
    client.put(f"/admin/medicines/{m.id}", headers=h, json={"is_active": False})
    assert db.query(MedicineAudit).filter_by(medicine_id=m.id).count() == 2


def test_null_on_required_fields_rejected(client, db, world):
    m = _med(db)
    r = client.put(f"/admin/medicines/{m.id}", headers=_h(world["admin"]),
                   json={"requires_prescription": None})
    assert r.status_code == 422


def test_duplicate_medicine_conflicts(client, db, world):
    _med(db, "Dup", "5mg", "Tablet")
    r = client.post("/admin/medicines", headers=_h(world["admin"]),
                    json={"name": "Dup", "strength": "5mg", "dosage_form": "Tablet"})
    assert r.status_code == 409


@pytest.mark.parametrize("value", ["=cmd|' /C calc'!A0", "+1", "-1", "@SUM(A1)"])
def test_formula_injection_rejected_on_create(client, world, value):
    r = client.post("/admin/medicines", headers=_h(world["admin"]), json={"name": value})
    assert r.status_code == 422


def test_control_characters_rejected(client, world):
    r = client.post("/admin/medicines", headers=_h(world["admin"]),
                    json={"name": "Bad\x07name"})
    assert r.status_code == 422


# ---- CSV import ----

def _import(client, admin, csv_text, dry_run=True):
    return client.post("/admin/medicines/import", headers=_h(admin),
                       data={"dry_run": str(dry_run).lower()},
                       files={"file": ("m.csv", csv_text.encode(), "text/csv")})


def test_import_dry_run_writes_nothing(client, db, world):
    r = _import(client, world["admin"], "name,strength\nAlpha1,5mg\nBeta2,10mg\n")
    body = r.json()
    assert r.status_code == 200 and body["valid_rows"] == 2 and body["committed"] is False
    assert db.query(Medicine).count() == 0


def test_import_commit_creates_rows_with_failsafe_rx(client, db, world):
    r = _import(client, world["admin"],
                "name,requires_prescription\nOneDrug,\nTwoDrug,false\n", dry_run=False)
    assert r.json()["created"] == 2
    rx = {m.name: m.requires_prescription for m in db.query(Medicine)}
    assert rx == {"OneDrug": True, "TwoDrug": False}
    assert db.query(MedicineAudit).count() == 1  # only the OTC one


def test_import_is_all_or_nothing(client, db, world):
    r = _import(client, world["admin"], "name\nGoodOne\n=EVIL()\n", dry_run=False)
    body = r.json()
    assert body["committed"] is False and body["created"] == 0 and len(body["errors"]) == 1
    assert body["errors"][0]["row"] == 3
    assert db.query(Medicine).count() == 0


def test_import_rejects_duplicates_and_existing(client, db, world):
    _med(db, "Exists", "", "")
    r = _import(client, world["admin"], "name\nExists\nNewOne\nnewone\n")
    messages = sorted(e["message"] for e in r.json()["errors"])
    assert messages == ["already in the catalog", "duplicate row in file"]


def test_import_rejects_bad_prescription_value(client, world):
    r = _import(client, world["admin"], "name,requires_prescription\nDrugX,maybe\n")
    assert r.json()["errors"][0]["message"].startswith("requires_prescription")


def test_import_header_checks(client, world):
    assert _import(client, world["admin"], "strength\n5mg\n").status_code == 422
    assert _import(client, world["admin"], "name,price\nA1,5\n").status_code == 422


def test_import_size_and_row_caps(client, world):
    big = "name\n" + "x" * 1_000_001
    assert _import(client, world["admin"], big).status_code == 413
    rows = "name\n" + "\n".join(f"Drug{i}" for i in range(2001)) + "\n"
    assert _import(client, world["admin"], rows).status_code == 422


def test_import_requires_utf8(client, world):
    r = client.post("/admin/medicines/import", headers=_h(world["admin"]),
                    files={"file": ("m.csv", b"name\n\xff\xfe\n", "text/csv")})
    assert r.status_code == 422
