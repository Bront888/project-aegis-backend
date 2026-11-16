"""Pharmacy open/closed toggle and the flat catalog offers list (16 Nov)."""
from datetime import date, datetime, time, timedelta, timezone

import pytest

from app import opening
from app.models import (
    AdminAuditLog, Medicine, PharmacistProfile, Pharmacy, PharmacyInventory, PharmacyOpenEvent,
    PharmacyServiceArea, Town, User, Lga, State,
)
from app.security import create_access_token, hash_password
from app.towns import normalize_town


def h(u):
    return {"Authorization": f"Bearer {create_access_token({'sub': u.email, 'role': u.role})}"}


def mk_user(db, role, email, **kw):
    u = User(full_name=role.title(), email=email, phone_number=email, hashed_password=hash_password("x"), role=role, **kw)
    db.add(u)
    db.commit()
    return u


def mk_pharmacist(db, ph, email, status="verified"):
    u = mk_user(db, "pharmacist", email, pharmacy_id=ph.id)
    db.add(PharmacistProfile(
        user_id=u.id, pcn_number=email, license_number=email, license_expiry_date=date(2030, 1, 1),
        professional_document="d", government_id_type="NIN", government_id_number="1",
        government_id_document="d", pharmacy_id=ph.id, professional_position="P",
        emergency_contact_name="e", emergency_contact_relationship="r", emergency_contact_phone="p",
        verification_status=status))
    db.commit()
    return u


@pytest.fixture
def w(db):
    st = State(id=1, name="Benue"); db.add(st); db.commit()
    lga = Lga(id=1, state_id=1, name="Oturkpo"); db.add(lga); db.commit()
    town = Town(id=1, lga_id=1, name="Otukpo", normalised_name="otukpo", search_name="otukpo"); db.add(town); db.commit()
    a = Pharmacy(name="Alpha", city="Otukpo", town_id=1)
    b = Pharmacy(name="Beta", city="Otukpo", town_id=1)
    db.add_all([a, b]); db.commit()
    for p in (a, b):
        db.add(PharmacyServiceArea(pharmacy_id=p.id, town="otukpo", display_name="Otukpo", town_id=1))
    vit = Medicine(name="Vitamin C", strength="500mg", dosage_form="Tablet", requires_prescription=False,
                   category="Vitamins", pack="Pack of 10")
    art = Medicine(name="Artemether", strength="20mg", dosage_form="Tablet", requires_prescription=True,
                   category="Malaria")
    db.add_all([vit, art]); db.commit()
    db.add_all([
        PharmacyInventory(pharmacy_id=a.id, medicine_id=vit.id, price_kobo=150000, stock_quantity=50, is_available=True),
        PharmacyInventory(pharmacy_id=b.id, medicine_id=vit.id, price_kobo=120000, stock_quantity=3, is_available=True),
        PharmacyInventory(pharmacy_id=a.id, medicine_id=art.id, price_kobo=300000, stock_quantity=10, is_available=True),
    ])
    db.commit()
    return dict(a=a, b=b, vit=vit, art=art, ph=mk_pharmacist(db, a, "ph@x.com"),
                ph_b=mk_pharmacist(db, b, "phb@x.com"), pend=mk_pharmacist(db, a, "pend@x.com", status="pending"),
                admin=mk_user(db, "admin", "admin@x.com"), patient=mk_user(db, "patient", "pat@x.com"))


# ---------- open / closed ----------

def test_pharmacist_toggles_own_pharmacy_only(client, db, w):
    r = client.put("/pharmacist/pharmacy/open", headers=h(w["ph"]), json={"open": False, "pharmacy_id": w["b"].id})
    assert r.status_code == 200 and r.json()["is_open"] is False and r.json()["pharmacy_id"] == w["a"].id
    db.expire_all()
    assert db.get(Pharmacy, w["a"].id).is_open is False and db.get(Pharmacy, w["b"].id).is_open is True
    assert client.put("/pharmacist/pharmacy/open", headers=h(w["pend"]), json={"open": True}).status_code == 403
    assert client.put("/pharmacist/pharmacy/open", headers=h(w["patient"]), json={"open": True}).status_code == 403
    assert client.put("/pharmacist/pharmacy/open", json={"open": True}).status_code == 401
    events = db.query(PharmacyOpenEvent).all()
    assert [(e.action, e.actor_id) for e in events] == [("close", w["ph"].id)]


def test_toggle_is_rate_limited(client, w):
    codes = [client.put("/pharmacist/pharmacy/open", headers=h(w["ph"]), json={"open": i % 2 == 0}).status_code
             for i in range(21)]
    assert codes[:20] == [200] * 20 and codes[20] == 429


def test_closed_pharmacy_shows_closed_and_refuses_checkout(client, db, w):
    client.put("/pharmacist/pharmacy/open", headers=h(w["ph"]), json={"open": False})
    listed = {p["name"]: p["is_open"] for p in client.get("/pharmacies").json()}
    assert listed == {"Alpha": False, "Beta": True}
    offers = {o["pharmacy_name"]: o["is_open"] for o in client.get(f"/catalog/medicines/{w['vit'].id}").json()["offers"]}
    assert offers == {"Alpha": False, "Beta": True}
    body = {"pharmacy_id": w["a"].id, "delivery_address": "12 Hospital Road, Otukpo",
            "items": [{"medicine_id": w["vit"].id, "quantity": 2}]}
    r = client.post("/orders/checkout", headers=h(w["patient"]), json=body)
    assert r.status_code == 409 and r.json()["detail"] == "This pharmacy is closed now"
    assert client.get("/coverage/check?town_id=1").json() == {"covered": True, "open_now": True}
    client.put("/pharmacist/pharmacy/open", headers=h(w["ph_b"]), json={"open": False})
    assert client.get("/coverage/check?town_id=1").json() == {"covered": True, "open_now": False}


def test_existing_orders_are_unaffected_by_closing(client, db, w):
    body = {"pharmacy_id": w["a"].id, "delivery_address": "12 Hospital Road, Otukpo",
            "items": [{"medicine_id": w["vit"].id, "quantity": 2}]}
    oid = client.post("/orders/checkout", headers=h(w["patient"]), json=body).json()["id"]
    client.put("/pharmacist/pharmacy/open", headers=h(w["ph"]), json={"open": False})
    r = client.get(f"/orders/{oid}", headers=h(w["patient"]))
    assert r.status_code == 200 and r.json()["status"] == "pending"


def test_auto_close_time(client, db, w):
    r = client.put("/pharmacist/pharmacy/hours", headers=h(w["ph"]), json={"auto_close_time": "25:00"})
    assert r.status_code == 422
    r = client.put("/pharmacist/pharmacy/hours", headers=h(w["ph"]), json={"auto_close_time": "21:30"})
    assert r.json()["auto_close_time"] == "21:30" and r.json()["open_until"] is not None
    # the next 21:30 Lagos time from a fixed moment
    now = datetime(2026, 11, 16, 19, 0)  # 20:00 Lagos
    assert opening.next_close(time(21, 30), now) == datetime(2026, 11, 16, 20, 30)
    late = datetime(2026, 11, 16, 21, 0)  # 22:00 Lagos: next day
    assert opening.next_close(time(21, 30), late) == datetime(2026, 11, 17, 20, 30)
    pharmacy = db.get(Pharmacy, w["a"].id)
    opening.set_open(pharmacy, True, now)
    assert opening.is_open(pharmacy, now) is True
    assert opening.is_open(pharmacy, datetime(2026, 11, 16, 20, 31)) is False  # forgot to close: closed anyway
    assert client.put("/pharmacist/pharmacy/hours", headers=h(w["ph"]), json={"auto_close_time": None}).json()["auto_close_time"] is None


def test_admin_override_is_audited(client, db, w):
    ah = h(w["admin"])
    r = client.put(f"/admin/pharmacies/{w['b'].id}/open", headers=ah, json={"open": False})
    assert r.status_code == 200 and r.json()["is_open"] is False
    r = client.put(f"/admin/pharmacies/{w['b'].id}/hours", headers=ah, json={"auto_close_time": "22:00"})
    assert r.json()["auto_close_time"] == "22:00"
    actions = [e.action for e in db.query(AdminAuditLog).all()]
    assert "pharmacy.open.update" in actions and "pharmacy.hours.update" in actions
    assert client.put(f"/admin/pharmacies/{w['b'].id}/open", headers=h(w["ph"]), json={"open": True}).status_code == 403
    assert client.put("/admin/pharmacies/9999/open", headers=ah, json={"open": True}).status_code == 404


def test_open_history_is_append_only(client, db, w):
    client.put("/pharmacist/pharmacy/open", headers=h(w["ph"]), json={"open": False})
    ev = db.query(PharmacyOpenEvent).one()
    ev.action = "open"
    with pytest.raises(ValueError):
        db.commit()
    db.rollback()


# ---------- offers ----------

def test_offers_rows_and_fields(client, db, w):
    body = client.get("/catalog/offers").json()
    assert body["total"] == 3
    first = body["items"][0]  # cheapest first
    assert first == {"medicine_id": w["vit"].id, "name": "Vitamin C", "generic_name": None, "strength": "500mg",
                     "dosage_form": "Tablet", "pack": "Pack of 10", "requires_prescription": False,
                     "category": "Vitamins", "pharmacy_id": w["b"].id, "pharmacy_name": "Beta", "town": "Otukpo",
                     "town_id": 1, "price_kobo": 120000, "stock_level": "low", "is_open": True}
    assert "stock_quantity" not in client.get("/catalog/offers").text
    names = [i["name"] for i in client.get("/catalog/offers?sort=name").json()["items"]]
    assert names == ["Artemether", "Vitamin C", "Vitamin C"]


def test_offers_filters(client, db, w):
    q = lambda s: client.get(f"/catalog/offers?{s}").json()
    assert q("category=malaria")["total"] == 1
    assert q("search=vit")["total"] == 2
    assert q("search=%25")["total"] == 0  # wildcards are literal
    assert q("requires_prescription=true")["total"] == 1
    assert q("min_price_kobo=130000&max_price_kobo=200000")["total"] == 1
    assert q("town_id=1")["total"] == 3 and q("town_id=999")["total"] == 0
    assert q("in_stock=true")["total"] == 3
    client.put("/pharmacist/pharmacy/open", headers=h(w["ph"]), json={"open": False})
    assert q("open_now=true")["total"] == 1 and q("open_now=false")["total"] == 2
    assert client.get("/catalog/offers?sort=stock").status_code == 422
    assert client.get("/catalog/offers?limit=51").status_code == 422
    assert client.get("/catalog/offers?min_price_kobo=-1").status_code == 422


def test_unavailable_offers_are_hidden(client, db, w):
    inv = db.query(PharmacyInventory).filter_by(pharmacy_id=w["a"].id, medicine_id=w["art"].id).one()
    inv.stock_quantity = 0
    w["vit"].is_active = False
    db.commit()
    assert client.get("/catalog/offers").json()["total"] == 0


def test_pack_is_set_by_admin_only(client, db, w):
    r = client.put(f"/admin/medicines/{w['art'].id}", headers=h(w["admin"]), json={"pack": "Pack of 6"})
    assert r.status_code == 200 and r.json()["pack"] == "Pack of 6"
    assert client.put(f"/admin/medicines/{w['art'].id}", headers=h(w["admin"]), json={"pack": "=HYPERLINK()"}).status_code == 422
    assert client.put(f"/admin/medicines/{w['art'].id}", headers=h(w["ph"]), json={"pack": "x"}).status_code == 403
