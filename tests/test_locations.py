"""Contract update #10: State -> LGA -> Town picked from a list."""
import json
from datetime import date

import pytest

from app import config, ratelimit
from app.locations import CHAIN_ERROR, DATA_DIR, load_reference_data, match_existing
from app.models import (
    AdminAuditLog, Lga, Medicine, Order, PharmacistProfile, Pharmacy, PharmacyInventory,
    PharmacyServiceArea, State, Town, User,
)
from app.security import create_access_token, hash_password
from app.towns import NOT_COVERED, normalize_town, search_key

ADDRESS = "12 Hospital Road, Otukpo, Benue"


def h(user):
    return {"Authorization": f"Bearer {create_access_token({'sub': user.email, 'role': user.role})}"}


def mk_user(db, role, email, **kw):
    u = User(full_name=role.title() + " Person", email=email, phone_number=email,
             hashed_password=hash_password("Passw0rd!x"), role=role, **kw)
    db.add(u)
    db.commit()
    return u


def town(db, lga, name, active=True):
    t = Town(lga_id=lga.id, name=name, normalised_name=normalize_town(name), search_name=search_key(name),
             source="osm", active=active)
    db.add(t)
    db.commit()
    return t


@pytest.fixture
def geo(db):
    load_reference_data(db, include_towns=False)
    db.commit()
    benue = db.query(State).filter_by(name="Benue").one()
    lagos = db.query(State).filter_by(name="Lagos").one()
    oturkpo = db.query(Lga).filter_by(state_id=benue.id, name="Oturkpo").one()
    makurdi = db.query(Lga).filter_by(state_id=benue.id, name="Makurdi").one()
    ikeja = db.query(Lga).filter_by(state_id=lagos.id, name="Ikeja").one()
    g = dict(benue=benue, lagos=lagos, oturkpo=oturkpo, makurdi=makurdi, ikeja=ikeja)
    g["otukpo"] = town(db, oturkpo, "Otukpo")
    g["adoka"] = town(db, oturkpo, "Adoka")
    g["makurdi_t"] = town(db, makurdi, "Makurdi")
    g["ikeja_t"] = town(db, ikeja, "Ikeja")
    g["hidden"] = town(db, oturkpo, "Old Place", active=False)
    g["admin"] = mk_user(db, "admin", "admin@x.com")
    g["patient"] = mk_user(db, "patient", "pat@x.com")
    return g


def chain(g, t="otukpo", lga="oturkpo", state="benue"):
    return {"state_id": g[state].id, "lga_id": g[lga].id, "town_id": g[t].id}


# ---------- committed data ----------

def test_data_files_have_official_counts():
    states = json.load(open(DATA_DIR / "ng_states.json"))
    lgas = json.load(open(DATA_DIR / "ng_lgas.json"))
    assert len(states) == 37 and len(lgas) == 774
    ids = {s["id"] for s in states}
    assert all(l["state_id"] in ids for l in lgas)
    assert len({(l["state_id"], normalize_town(l["name"])) for l in lgas}) == 774
    per = {s["name"]: sum(1 for l in lgas if l["state_id"] == s["id"]) for s in states}
    assert per["Kano"] == 44 and per["Benue"] == 23 and per["Federal Capital Territory"] == 6
    sources = json.load(open(DATA_DIR / "SOURCES.json"))
    assert "CC BY 4.0" in sources["states_and_lgas"]["licence"]


def test_server_never_fetches_location_data():
    import pathlib
    for path in ["app/locations.py", "app/routers/locations.py", "app/routers/admin_locations.py", "app/coverage.py"]:
        src = pathlib.Path(path).read_text()
        for bad in ("import requests", "from requests", "httpx", "urllib", "overpass", "nominatim",
                    "openstreetmap.org", "aiohttp"):
            assert bad not in src, (path, bad)


# ---------- public endpoints ----------

def test_public_lists(client, geo):
    states = client.get("/locations/states")
    assert states.status_code == 200 and len(states.json()) == 37
    assert "max-age" in states.headers["cache-control"]
    assert set(states.json()[0]) == {"id", "name"}
    lgas = client.get(f"/locations/states/{geo['benue'].id}/lgas").json()
    assert len(lgas) == 23 and {"id": geo["oturkpo"].id, "name": "Oturkpo"} in lgas
    towns = client.get(f"/locations/lgas/{geo['oturkpo'].id}/towns").json()
    assert towns == [{"id": geo["adoka"].id, "name": "Adoka"}, {"id": geo["otukpo"].id, "name": "Otukpo"}]
    assert client.get(f"/locations/lgas/{geo['oturkpo'].id}/towns?search=TUK").json() == [
        {"id": geo["otukpo"].id, "name": "Otukpo"}]
    detail = client.get(f"/locations/towns/{geo['otukpo'].id}").json()
    assert detail == {"id": geo["otukpo"].id, "name": "Otukpo",
                      "lga": {"id": geo["oturkpo"].id, "name": "Oturkpo"},
                      "state": {"id": geo["benue"].id, "name": "Benue"}}


def test_public_bounds_and_hidden(client, geo):
    assert client.get("/locations/states/999/lgas").status_code == 404
    assert client.get("/locations/lgas/99999/towns").status_code == 404
    assert client.get(f"/locations/towns/{geo['hidden'].id}").status_code == 404
    r = client.get(f"/locations/lgas/{geo['oturkpo'].id}/towns", params={"search": "x" * 41})
    assert r.status_code == 422 and "x" * 41 not in r.text
    # LIKE wildcards are matched literally, SQL text is just data
    for s in ["%", "_", "' OR 1=1 --"]:
        assert client.get(f"/locations/lgas/{geo['oturkpo'].id}/towns", params={"search": s}).json() == []


def test_public_location_reads_rate_limited(client, geo, monkeypatch):
    monkeypatch.setattr(config, "PUBLIC_READS_PER_MINUTE", 2)
    ratelimit.reset()
    codes = [client.get("/locations/states").status_code for _ in range(3)]
    assert codes == [200, 200, 429]


# ---------- the id chain ----------

@pytest.mark.parametrize("bad", [
    lambda g: chain(g, t="makurdi_t"),                      # town not in that LGA
    lambda g: chain(g, lga="ikeja", t="ikeja_t"),          # LGA not in that state
    lambda g: {**chain(g), "town_id": 999999},             # unknown town
    lambda g: {**chain(g), "state_id": 999},               # unknown state
    lambda g: {"town_id": g["otukpo"].id},                 # partial
    lambda g: chain(g, t="hidden"),                         # hidden town
])
def test_chain_mismatch_refused_at_signup(client, geo, bad):
    body = {"full_name": "New Patient", "email": "new@x.com", "phone_number": "0801", "password": "Passw0rd!x",
            **bad(geo)}
    r = client.post("/users/register", json=body)
    assert r.status_code == 422 and r.json() == {"detail": CHAIN_ERROR}
    assert client.post("/users/login", json={"email": "new@x.com", "password": "Passw0rd!x"}).status_code == 401


def test_patient_signup_and_change_location(client, geo, db):
    body = {"full_name": "New Patient", "email": "new@x.com", "phone_number": "0801", "password": "Passw0rd!x",
            **chain(geo)}
    r = client.post("/users/register", json=body)
    assert r.status_code == 200 and r.json()["location"]["name"] == "Otukpo"
    user = db.query(User).filter_by(email="new@x.com").one()
    me = client.get("/users/me", headers=h(user)).json()
    assert me["location"]["lga"]["name"] == "Oturkpo" and me["location"]["state"]["name"] == "Benue"
    r = client.patch("/users/me", headers=h(user), json=chain(geo, t="makurdi_t", lga="makurdi"))
    assert r.status_code == 200 and r.json()["location"]["name"] == "Makurdi"
    r = client.patch("/users/me", headers=h(user), json=chain(geo, t="ikeja_t"))
    assert r.status_code == 422
    db.expire_all()
    assert db.get(User, user.id).town_id == geo["makurdi_t"].id


def test_flag_on_requires_location_and_refuses_free_text(client, geo, db, monkeypatch):
    monkeypatch.setattr(config, "REQUIRE_TOWN_IDS", True)
    body = {"full_name": "New Patient", "email": "new@x.com", "phone_number": "0801", "password": "Passw0rd!x"}
    assert client.post("/users/register", json=body).status_code == 422
    assert client.post("/users/register", json={**body, **chain(geo)}).status_code == 200
    ah = h(geo["admin"])
    assert client.post("/pharmacies", headers=ah, json={"name": "P", "city": "Otukpo"}).status_code == 422
    r = client.post("/pharmacies", headers=ah, json={"name": "P", **chain(geo), "street_address": "1 Market Rd"})
    assert r.status_code == 201 and r.json()["city"] == "Otukpo" and r.json()["town_id"] == geo["otukpo"].id
    pid = r.json()["id"]
    assert client.put(f"/admin/pharmacies/{pid}/service-areas", headers=ah, json={"towns": ["Otukpo"]}).status_code == 422
    assert client.get("/coverage/check?town=Otukpo").status_code == 422
    assert client.get("/catalog/medicines?town=Otukpo").status_code == 422
    order = {"pharmacy_id": pid, "delivery_address": ADDRESS, "delivery_town": "Otukpo",
             "items": [{"medicine_id": 1, "quantity": 1}]}
    r = client.post("/orders/checkout", headers=h(geo["patient"]), json=order)
    assert r.status_code == 422


def test_production_refuses_flag_off(monkeypatch):
    import importlib
    import app.config as cfg
    try:
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("TOTP_ENCRYPTION_KEY", "kX0D1wC1n2pQ8Q7bqGcI1xM1sT6m9tYp0vV3Kc4bL2Y=")
        monkeypatch.setenv("REQUIRE_TOWN_IDS", "false")
        with pytest.raises(RuntimeError):
            importlib.reload(cfg)
        monkeypatch.delenv("REQUIRE_TOWN_IDS")
        fresh = importlib.reload(cfg)
        assert fresh.REQUIRE_TOWN_IDS is True
    finally:
        monkeypatch.setenv("APP_ENV", "test")
        monkeypatch.delenv("TOTP_ENCRYPTION_KEY", raising=False)
        monkeypatch.delenv("REQUIRE_TOWN_IDS", raising=False)
        importlib.reload(cfg)


# ---------- checkout, service areas, coverage, catalog with ids ----------

@pytest.fixture
def shop(client, db, geo):
    ah = h(geo["admin"])
    a = client.post("/pharmacies", headers=ah, json={"name": "Alpha", **chain(geo)}).json()
    b = client.post("/pharmacies", headers=ah, json={"name": "Beta", **chain(geo, t="makurdi_t", lga="makurdi")}).json()
    med = Medicine(name="Vitamin C", strength="500mg", dosage_form="Tablet", requires_prescription=False)
    db.add(med)
    db.commit()
    for p in (a, b):
        db.add(PharmacyInventory(pharmacy_id=p["id"], medicine_id=med.id, price_kobo=150000,
                                 stock_quantity=50, is_available=True))
    db.commit()
    return dict(geo, a=a, b=b, med=med, ah=ah)


def order_body(s, pharmacy, **extra):
    return {"pharmacy_id": pharmacy["id"], "delivery_address": ADDRESS,
            "items": [{"medicine_id": s["med"].id, "quantity": 2}], **extra}


def test_service_areas_by_id(client, shop):
    url = f"/admin/pharmacies/{shop['a']['id']}/service-areas"
    body = client.get(url, headers=shop["ah"]).json()
    assert body["towns"] == [{"id": shop["otukpo"].id, "name": "Otukpo",
                              "lga": {"id": shop["oturkpo"].id, "name": "Oturkpo"},
                              "state": {"id": shop["benue"].id, "name": "Benue"}}]
    r = client.put(url, headers=shop["ah"], json={"town_ids": [shop["otukpo"].id, shop["adoka"].id, shop["otukpo"].id]})
    assert r.status_code == 200 and [t["name"] for t in r.json()["towns"]] == ["Adoka", "Otukpo"]
    for bad in ([999999], [shop["hidden"].id], [0], [shop["otukpo"].id] * 0 + [-1]):
        r = client.put(url, headers=shop["ah"], json={"town_ids": bad})
        assert r.status_code == 422
    assert client.put(url, headers=shop["ah"], json={"town_ids": list(range(1, 22))}).status_code == 422
    assert client.put(url, headers=shop["ah"], json={}).status_code == 422


def test_checkout_by_town_id(client, shop, db):
    p = h(shop["patient"])
    r = client.post("/orders/checkout", headers=p, json=order_body(shop, shop["a"], delivery_town_id=shop["otukpo"].id))
    assert r.status_code == 201, r.text
    assert r.json()["delivery_town"] == "Otukpo" and r.json()["delivery_town_id"] == shop["otukpo"].id
    # Beta's town does not let the patient order from Alpha
    r = client.post("/orders/checkout", headers=p, json=order_body(shop, shop["a"], delivery_town_id=shop["makurdi_t"].id))
    assert r.status_code == 422 and r.json() == {"detail": NOT_COVERED}
    r = client.post("/orders/checkout", headers=p, json=order_body(shop, shop["a"], delivery_town_id=999999))
    assert r.status_code == 422 and r.json() == {"detail": NOT_COVERED}


def test_coverage_and_catalog_by_id(client, shop):
    towns = client.get("/coverage/towns").json()
    assert [(t["id"], t["display_name"], t["lga"]["name"], t["state"]["name"]) for t in towns] == [
        (shop["makurdi_t"].id, "Makurdi", "Makurdi", "Benue"), (shop["otukpo"].id, "Otukpo", "Oturkpo", "Benue")]
    assert client.get(f"/coverage/check?town_id={shop['otukpo'].id}").json() == {"covered": True}
    assert client.get(f"/coverage/check?town_id={shop['ikeja_t'].id}").json() == {"covered": False}
    assert client.get("/coverage/check?town_id=999999").json() == {"covered": False}
    items = client.get(f"/catalog/medicines?town_id={shop['otukpo'].id}").json()["items"]
    assert items[0]["pharmacies_available"] == 1
    assert client.get(f"/catalog/medicines?town_id={shop['ikeja_t'].id}").json() == {"items": [], "total": 0}
    offers = client.get(f"/catalog/medicines/{shop['med'].id}?town_id={shop['makurdi_t'].id}").json()["offers"]
    assert [o["pharmacy_name"] for o in offers] == ["Beta"]


def test_hidden_town_not_offered_but_old_orders_unchanged(client, shop, db):
    p = h(shop["patient"])
    oid = client.post("/orders/checkout", headers=p,
                      json=order_body(shop, shop["a"], delivery_town_id=shop["otukpo"].id)).json()["id"]
    r = client.put(f"/admin/locations/towns/{shop['otukpo'].id}", headers=shop["ah"], json={"active": False})
    assert r.status_code == 200 and r.json()["active"] is False
    assert {"id": shop["otukpo"].id, "name": "Otukpo"} not in client.get(f"/locations/lgas/{shop['oturkpo'].id}/towns").json()
    assert client.get(f"/coverage/check?town_id={shop['otukpo'].id}").json() == {"covered": False}
    assert shop["otukpo"].id not in [t["id"] for t in client.get("/coverage/towns").json()]
    r = client.post("/orders/checkout", headers=p, json=order_body(shop, shop["a"], delivery_town_id=shop["otukpo"].id))
    assert r.status_code == 422
    db.expire_all()
    order = db.get(Order, oid)
    assert order.delivery_town == "Otukpo" and order.delivery_town_id == shop["otukpo"].id
    # renaming later does not rewrite the order either
    client.put(f"/admin/locations/towns/{shop['otukpo'].id}", headers=shop["ah"], json={"name": "Otukpo Town"})
    db.expire_all()
    assert db.get(Order, oid).delivery_town == "Otukpo"


# ---------- admin town editing ----------

def test_admin_town_editing_and_audit(client, geo, db):
    ah = h(geo["admin"])
    r = client.post("/admin/locations/towns", headers=ah, json={"lga_id": geo["oturkpo"].id, "name": "Upu"})
    assert r.status_code == 201 and r.json()["source"] == "admin" and r.json()["state"]["name"] == "Benue"
    tid = r.json()["id"]
    assert client.post("/admin/locations/towns", headers=ah, json={"lga_id": geo["oturkpo"].id, "name": " upu "}).status_code == 409
    assert client.post("/admin/locations/towns", headers=ah, json={"lga_id": 999999, "name": "Upu"}).status_code == 422
    for bad in ["<b>x</b>", "Оtukpo", "x", "y" * 81]:
        r = client.post("/admin/locations/towns", headers=ah, json={"lga_id": geo["oturkpo"].id, "name": bad})
        assert r.status_code == 422 and bad not in r.text
    assert client.put(f"/admin/locations/towns/{tid}", headers=ah, json={"name": "Adoka"}).status_code == 409
    assert client.put(f"/admin/locations/towns/{tid}", headers=ah, json={"name": "Upu Market"}).json()["name"] == "Upu Market"
    assert client.put("/admin/locations/towns/999999", headers=ah, json={"active": False}).status_code == 404
    actions = [e.action for e in db.query(AdminAuditLog).all()]
    assert actions.count("location.town.create") == 1 and actions.count("location.town.update") == 1


def test_only_admins_edit_towns(client, geo, db):
    ph = mk_user(db, "pharmacist", "ph@x.com")
    for u in (ph, geo["patient"]):
        assert client.post("/admin/locations/towns", headers=h(u), json={"lga_id": geo["oturkpo"].id, "name": "Upu"}).status_code == 403
        assert client.put(f"/admin/locations/towns/{geo['otukpo'].id}", headers=h(u), json={"active": False}).status_code == 403
        assert client.get("/admin/locations/migration-report", headers=h(u)).status_code == 403
    assert client.post("/admin/locations/towns", json={"lga_id": 1, "name": "Upu"}).status_code == 401


# ---------- migration report: never guesses ----------

def test_migration_report_and_exact_matching(client, geo, db):
    # a second "Adoka" in another LGA makes that name ambiguous
    town(db, geo["makurdi"], "Adoka")
    p1 = Pharmacy(name="Legacy One", city="Otukpo")
    p2 = Pharmacy(name="Legacy Two", city="Adoka")
    p3 = Pharmacy(name="Legacy Three", city="Atlantis")
    db.add_all([p1, p2, p3])
    db.commit()
    for p in (p1, p2, p3):
        db.add(PharmacyServiceArea(pharmacy_id=p.id, town=normalize_town(p.city), display_name=p.city))
    db.commit()
    r = client.post("/admin/locations/auto-match", headers=h(geo["admin"]))
    assert r.json() == {"service_areas": 1, "pharmacies": 1}
    db.expire_all()
    assert db.get(Pharmacy, p1.id).town_id == geo["otukpo"].id
    assert db.get(Pharmacy, p2.id).town_id is None and db.get(Pharmacy, p3.id).town_id is None
    report = client.get("/admin/locations/migration-report", headers=h(geo["admin"])).json()
    by = {e["pharmacy_name"]: e for e in report["pharmacies"]}
    assert set(by) == {"Legacy Two", "Legacy Three"}
    assert by["Legacy Two"]["reason"] == "ambiguous" and len(by["Legacy Two"]["candidates"]) == 2
    assert by["Legacy Three"]["reason"] == "no_match" and by["Legacy Three"]["candidates"] == []
    assert {e["town_text"] for e in report["service_areas"]} == {"Adoka", "Atlantis"}
    assert "location.auto_match" in [e.action for e in db.query(AdminAuditLog).all()]


# ---------- onboarding and personal data ----------

def _pharmacist_body(g, pharmacy_id, **loc):
    return {"full_name": "Ada Obi", "email": "ada@x.com", "phone_number": "0809", "password": "Passw0rd!x",
            "date_of_birth": "1990-01-01", "residential_address": "1 Road", "pcn_number": "PCN1",
            "license_number": "L1", "license_expiry_date": "2030-01-01", "professional_document": "docs/a.pdf",
            "government_id_type": "NIN", "government_id_number": "1", "government_id_document": "docs/b.pdf",
            "pharmacy_id": pharmacy_id, "professional_position": "Pharmacist", "emergency_contact_name": "E",
            "emergency_contact_relationship": "Sister", "emergency_contact_phone": "0802", **loc}


def test_pharmacist_onboarding_and_first_area_on_approval(client, geo, db):
    pharmacy = Pharmacy(name="New Pharmacy", city="Otukpo")
    db.add(pharmacy)
    db.commit()
    r = client.post("/users/register/pharmacist", json=_pharmacist_body(geo, pharmacy.id, **chain(geo, t="makurdi_t")))
    assert r.status_code == 422
    r = client.post("/users/register/pharmacist", json=_pharmacist_body(geo, pharmacy.id, **chain(geo)))
    assert r.status_code == 201, r.text
    uid = r.json()["id"]
    detail = client.get(f"/admin/verifications/pharmacists/{uid}", headers=h(geo["admin"])).json()
    assert detail["location"]["name"] == "Otukpo"
    # before approval the pharmacy has no listed service area
    assert db.query(PharmacyServiceArea).filter_by(pharmacy_id=pharmacy.id).count() == 0
    assert client.post(f"/admin/verifications/pharmacists/{uid}/approve", headers=h(geo["admin"])).status_code == 200
    db.expire_all()
    areas = db.query(PharmacyServiceArea).filter_by(pharmacy_id=pharmacy.id).all()
    assert [(a.town_id, a.display_name) for a in areas] == [(geo["otukpo"].id, "Otukpo")]
    assert db.get(Pharmacy, pharmacy.id).town_id == geo["otukpo"].id


def test_home_town_is_private(client, geo, db):
    patient = geo["patient"]
    patient.state_id, patient.lga_id, patient.town_id = geo["benue"].id, geo["oturkpo"].id, geo["otukpo"].id
    db.commit()
    for path in ["/locations/states", f"/locations/towns/{geo['otukpo'].id}", "/coverage/towns", "/pharmacies"]:
        assert "pat@x.com" not in client.get(path).text
    other = mk_user(db, "patient", "other@x.com")
    assert client.get("/users/me", headers=h(other)).json()["location"] is None


def test_public_pharmacy_list_hides_commission(client, geo, db):
    db.add(Pharmacy(name="Rate", city="Otukpo", commission_rate_bps=500))
    db.commit()
    body = client.get("/pharmacies").text
    assert "commission" not in body
    assert "commission" not in client.get("/pharmacies/1").text
    assert client.get("/search?city=%25").json() == []  # wildcard is literal


def test_committed_town_list(client, db):
    towns = json.load(open(DATA_DIR / "ng_towns.json"))
    lgas = {l["id"]: l for l in json.load(open(DATA_DIR / "ng_lgas.json"))}
    states = {s["id"]: s["name"] for s in json.load(open(DATA_DIR / "ng_states.json"))}
    assert len(towns) > 15000
    assert len({t["id"] for t in towns}) == len(towns)
    assert len({(t["lga_id"], normalize_town(t["name"])) for t in towns}) == len(towns)
    assert all(t["lga_id"] in lgas for t in towns)
    where = {(t["name"], lgas[t["lga_id"]]["name"], states[lgas[t["lga_id"]]["state_id"]]) for t in towns}
    for expected in [("Otukpo", "Oturkpo", "Benue"), ("Makurdi", "Makurdi", "Benue"), ("Ikeja", "Ikeja", "Lagos"),
                     ("Ugbokolo", "Okpokwu", "Benue"), ("Kaduna", "Kaduna North", "Kaduna")]:
        assert expected in where, expected
    sources = json.load(open(DATA_DIR / "SOURCES.json"))
    assert "ODbL" in sources["towns"]["licence"]


def test_search_ignores_accents(client, db, geo):
    t = town(db, geo["oturkpo"], "Ìbàdàn")
    found = client.get(f"/locations/lgas/{geo['oturkpo'].id}/towns?search=ibadan").json()
    assert {"id": t.id, "name": "Ìbàdàn"} in found


def test_429_carries_retry_after(client, geo, monkeypatch):
    monkeypatch.setattr(config, "PUBLIC_READS_PER_MINUTE", 1)
    ratelimit.reset()
    client.get("/locations/states")
    r = client.get("/locations/states")
    assert r.status_code == 429 and r.headers["retry-after"] == "60"


def test_town_requests(client, geo, db):
    ph = mk_user(db, "pharmacist", "ph@x.com")
    url = "/locations/town-requests"
    body = {"lga_id": geo["oturkpo"].id, "name": "Upu Market"}
    assert client.post(url, headers=h(geo["patient"]), json=body).status_code == 403
    assert client.post(url, json=body).status_code == 401
    r = client.post(url, headers=h(ph), json={**body, "name": "<script>"})
    assert r.status_code == 422 and "<script>" not in r.text
    assert client.post(url, headers=h(ph), json={**body, "lga_id": 999999}).status_code == 422
    first = client.post(url, headers=h(ph), json=body)
    assert first.status_code == 201 and first.json()["status"] == "pending"
    assert client.post(url, headers=h(ph), json=body).json()["id"] == first.json()["id"]  # no duplicates
    codes = [client.post(url, headers=h(ph), json={**body, "name": f"Place {c}"}).status_code for c in "ABCD"]
    assert codes[-1] == 429
    assert [x["name"] for x in client.get("/locations/town-requests/mine", headers=h(ph)).json()][-1] == "Upu Market"
    # the typed name is never a town
    assert "Upu Market" not in client.get(f"/locations/lgas/{geo['oturkpo'].id}/towns").text
    ah = h(geo["admin"])
    listed = client.get("/admin/locations/town-requests", headers=ah).json()
    rid = [x["id"] for x in listed if x["name"] == "Upu Market"][0]
    assert client.post(f"/admin/locations/town-requests/{rid}/resolve", headers=ah,
                       json={"action": "added", "town_id": geo["ikeja_t"].id}).status_code == 422
    new = client.post("/admin/locations/towns", headers=ah, json={"lga_id": geo["oturkpo"].id, "name": "Upu Market"}).json()
    r = client.post(f"/admin/locations/town-requests/{rid}/resolve", headers=ah, json={"action": "added", "town_id": new["id"]})
    assert r.json() == {"id": rid, "status": "added", "town_id": new["id"]}
    assert client.post(f"/admin/locations/town-requests/{rid}/resolve", headers=ah, json={"action": "rejected"}).status_code == 409
    assert client.get("/admin/locations/town-requests", headers=h(ph)).status_code == 403
    assert "location.town_request.resolve" in [e.action for e in db.query(AdminAuditLog).all()]
