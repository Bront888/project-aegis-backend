"""GET /pharmacist/medicines: read-only master-list search for verified pharmacists."""
from app import config
from app.models import Medicine
from tests.test_checkout import _h, w  # noqa: F401

URL = "/pharmacist/medicines"


def test_lists_active_medicines_and_marks_my_list(client, db, w):
    db.add(Medicine(name="Paracetamol", strength="500mg", dosage_form="Tablet", requires_prescription=True))
    db.add(Medicine(name="Retired drug", strength="1mg", dosage_form="Tablet", is_active=False))
    db.commit()
    r = client.get(URL, headers=_h(w["ph_b"]))  # pharmacy B sells nothing yet
    assert r.status_code == 200
    d = r.json()
    assert d["total"] == 3 and [i["name"] for i in d["items"]] == ["Amoxicillin", "Paracetamol", "Vitamin C"]
    assert not any(i["on_my_list"] for i in d["items"])
    mine = {i["name"]: i["on_my_list"] for i in client.get(URL, headers=_h(w["ph"])).json()["items"]}
    assert mine == {"Amoxicillin": True, "Paracetamol": False, "Vitamin C": True}


def test_no_prices_stock_or_pharmacies(client, w):
    item = client.get(URL, headers=_h(w["ph_b"])).json()["items"][0]
    assert set(item) == {"id", "name", "generic_name", "strength", "dosage_form", "category", "pack",
                         "requires_prescription", "on_my_list"}
    assert "2500" not in client.get(URL, headers=_h(w["ph_b"])).text


def test_search_is_literal_and_bounded(client, db, w):
    db.add(Medicine(name="Zinc 100%", strength="20mg", dosage_form="Tablet", generic_name="zinc sulfate"))
    db.commit()
    names = lambda q: [i["name"] for i in client.get(URL, params={"search": q}, headers=_h(w["ph"])).json()["items"]]
    assert names("amox") == ["Amoxicillin"]
    assert names("SULFATE") == ["Zinc 100%"]     # generic name, case-insensitive
    assert names("%") == ["Zinc 100%"]           # wildcard matched literally
    assert names("_") == []
    assert names("'; DROP TABLE medicines;--") == []
    assert client.get(URL, params={"search": "x" * 81}, headers=_h(w["ph"])).status_code == 422
    assert client.get(URL, params={"limit": 51}, headers=_h(w["ph"])).status_code == 422


def test_paging(client, db, w):
    db.add_all([Medicine(name=f"Med {i:02d}", strength="1mg", dosage_form="Tablet") for i in range(25)])
    db.commit()
    first = client.get(URL, params={"limit": 20}, headers=_h(w["ph"])).json()
    rest = client.get(URL, params={"limit": 20, "offset": 20}, headers=_h(w["ph"])).json()
    assert first["total"] == 27 and len(first["items"]) == 20 and len(rest["items"]) == 7


def test_only_verified_pharmacists(client, db, w):
    from app.models import PharmacistProfile
    for who in ("patient", "courier", "admin"):
        assert client.get(URL, headers=_h(w[who])).status_code == 403
    assert client.get(URL).status_code == 401
    db.query(PharmacistProfile).filter_by(user_id=w["ph"].id).update({"verification_status": "pending"})
    db.commit()
    assert client.get(URL, headers=_h(w["ph"])).status_code == 403


def test_add_from_search_uses_existing_upsert_and_cannot_change_prescription(client, db, w):
    para = Medicine(name="Paracetamol", strength="500mg", dosage_form="Tablet", requires_prescription=True)
    db.add(para)
    db.commit()
    mid = client.get(URL, params={"search": "para"}, headers=_h(w["ph_b"])).json()["items"][0]["id"]
    r = client.put(f"/pharmacist/inventory/{mid}", headers=_h(w["ph_b"]),
                   json={"price_kobo": 50000, "stock_quantity": 10, "is_available": True,
                         "requires_prescription": False})
    assert r.status_code in (200, 422)
    db.refresh(para)
    assert para.requires_prescription is True  # pharmacists never change it
    ok = client.put(f"/pharmacist/inventory/{mid}", headers=_h(w["ph_b"]),
                    json={"price_kobo": 50000, "stock_quantity": 10, "is_available": True})
    assert ok.status_code == 200
    db.refresh(para)
    assert para.requires_prescription is True
    item = client.get(URL, params={"search": "para"}, headers=_h(w["ph_b"])).json()["items"][0]
    assert item["on_my_list"] is True


def test_rate_limited(client, w, monkeypatch):
    from app.ratelimit import reset
    monkeypatch.setattr(config, "PUBLIC_READS_PER_MINUTE", 2)
    reset()
    for _ in range(2):
        client.get(URL, headers=_h(w["ph"]))
    assert client.get(URL, headers=_h(w["ph"])).status_code == 429


def test_closed_in_prelaunch(client, w, monkeypatch):
    monkeypatch.setattr(config, "PRELAUNCH_MODE", True)
    assert client.get(URL, headers=_h(w["ph"])).status_code == 404
