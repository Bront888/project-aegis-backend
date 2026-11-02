from datetime import date, datetime, timedelta, timezone

import pytest

from app import config
from app.checkout import expire_stale_orders
from app.models import (
    CourierProfile,
    Medicine,
    Order,
    OrderItem,
    Payment,
    PharmacistProfile,
    Pharmacy,
    PharmacyInventory,
    Prescription,
    User,
)
from app.pricing import compute_fees, service_fee_kobo
from app.security import create_access_token, hash_password


def _h(user):
    return {"Authorization": f"Bearer {create_access_token({'sub': user.email, 'role': user.role})}"}


def _user(db, role, email, **kw):
    u = User(full_name=role, email=email, phone_number=email, hashed_password=hash_password("x"),
             role=role, **kw)
    db.add(u)
    db.commit()
    return u


def _pharmacist(db, pharmacy, email="ph@x.com"):
    u = _user(db, "pharmacist", email, pharmacy_id=pharmacy.id)
    db.add(PharmacistProfile(
        user_id=u.id, pcn_number=email + "p", license_number=email + "l",
        license_expiry_date=date(2030, 1, 1), professional_document="d",
        government_id_type="NIN", government_id_number="1", government_id_document="d",
        pharmacy_id=pharmacy.id, professional_position="P", emergency_contact_name="e",
        emergency_contact_relationship="r", emergency_contact_phone="p",
        verification_status="verified"))
    db.commit()
    return u


def _courier(db, email="co@x.com"):
    u = _user(db, "courier", email)
    db.add(CourierProfile(
        user_id=u.id, government_id_type="NIN", government_id_number="1",
        government_id_document="d", profile_document="d", vehicle_type="bike",
        vehicle_registration_number="v", driver_license_number=email + "dl",
        driver_license_expiry_date=date(2030, 1, 1), driver_license_document="d",
        delivery_coverage_area="Lagos", emergency_contact_name="e",
        emergency_contact_relationship="r", emergency_contact_phone="p",
        verification_status="verified"))
    db.commit()
    return u


ADDRESS = "12 Allen Avenue, Ikeja, Lagos"


@pytest.fixture
def w(db):
    a = Pharmacy(name="Alpha", city="Lagos")
    b = Pharmacy(name="Beta", city="Abuja")
    db.add_all([a, b])
    db.commit()
    otc = Medicine(name="Vitamin C", strength="500mg", dosage_form="Tablet",
                   requires_prescription=False, category="Vitamins")
    rx = Medicine(name="Amoxicillin", strength="250mg", dosage_form="Capsule",
                  requires_prescription=True, category="Antibiotics")
    db.add_all([otc, rx])
    db.commit()
    inv_otc = PharmacyInventory(pharmacy_id=a.id, medicine_id=otc.id, price_kobo=150000, stock_quantity=10)
    inv_rx = PharmacyInventory(pharmacy_id=a.id, medicine_id=rx.id, price_kobo=250000, stock_quantity=10)
    db.add_all([inv_otc, inv_rx])
    db.commit()
    return {
        "a": a, "b": b, "otc": otc, "rx": rx, "inv_otc": inv_otc, "inv_rx": inv_rx,
        "patient": _user(db, "patient", "pat@x.com"),
        "other": _user(db, "patient", "other@x.com"),
        "ph": _pharmacist(db, a, "pha@x.com"),
        "ph_b": _pharmacist(db, b, "phb@x.com"),
        "admin": _user(db, "admin", "admin@x.com"),
        "courier": _courier(db),
    }


def _checkout(client, w, items=None, user=None, address=ADDRESS, pharmacy=None):
    items = items if items is not None else [{"medicine_id": w["otc"].id, "quantity": 2}]
    return client.post("/orders/checkout", headers=_h(user or w["patient"]), json={
        "pharmacy_id": (pharmacy or w["a"]).id, "delivery_address": address, "items": items})


def _stock(db, inv):
    db.expire_all()
    return db.get(PharmacyInventory, inv.id).stock_quantity


# ---- pricing ----

def test_service_fee_tiers_match_the_contract():
    assert service_fee_kobo(999_900) == 19_990      # N9,999 -> N199.90
    assert service_fee_kobo(1_500_000) == 29_990    # N15,000 -> N299.90
    assert service_fee_kobo(2_000_000) == 39_990    # N20,000 -> N399.90
    assert service_fee_kobo(1_000_000) == 29_990    # boundary placeholder


def test_compute_fees_adds_up_and_commission_floors():
    f = compute_fees(333_333, commission_bps=700)
    assert f.total_kobo == f.subtotal_kobo + f.service_fee_kobo + f.delivery_fee_kobo
    assert f.commission_kobo == 23_333 and f.pharmacy_payout_kobo == 333_333 - 23_333
    with pytest.raises(ValueError):
        compute_fees(1000, commission_bps=10_001)


# ---- happy path and snapshot ----

def test_checkout_computes_everything_on_the_server(client, db, w):
    r = client.post("/orders/checkout", headers=_h(w["patient"]), json={
        "pharmacy_id": w["a"].id, "delivery_address": ADDRESS,
        # prices sent by a hostile client must be ignored
        "items": [{"medicine_id": w["otc"].id, "quantity": 2, "unit_price_kobo": 1, "price_kobo": 1}],
    })
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["items"] == [{"medicine_id": w["otc"].id, "medicine_name": "Vitamin C",
                              "unit_price_kobo": 150000, "quantity": 2}]
    assert body["subtotal_kobo"] == 300000
    assert body["service_fee_kobo"] == 19990 and body["delivery_fee_kobo"] == 60000
    assert body["total_kobo"] == 300000 + 19990 + 60000
    assert body["prescription_review"] == "not_required" and body["payment_allowed"] is True
    assert body["status"] == "pending" and body["delivery_address"] == ADDRESS
    assert _stock(db, w["inv_otc"]) == 8


def test_amounts_are_frozen_when_config_or_price_changes(client, db, w, monkeypatch):
    oid = _checkout(client, w).json()["id"]
    monkeypatch.setattr(config, "DELIVERY_FEE_KOBO", 99999)
    w["inv_otc"].price_kobo = 999999
    db.commit()
    body = client.get(f"/orders/{oid}", headers=_h(w["patient"])).json()
    assert body["delivery_fee_kobo"] == 60000 and body["items"][0]["unit_price_kobo"] == 150000


def test_commission_uses_pharmacy_rate_when_set(client, db, w):
    w["a"].commission_rate_bps = 500
    db.commit()
    oid = _checkout(client, w).json()["id"]
    order = db.get(Order, oid)
    assert order.commission_bps == 500 and order.commission_kobo == 15000
    assert order.pharmacy_payout_kobo == 285000


# ---- validation ----

def test_checkout_errors(client, db, w):
    assert _checkout(client, w, pharmacy=type("P", (), {"id": 9999})()).status_code == 404
    assert _checkout(client, w, items=[]).status_code == 422
    assert _checkout(client, w, items=[{"medicine_id": w["otc"].id, "quantity": 0}]).status_code == 422
    dup = [{"medicine_id": w["otc"].id, "quantity": 1}] * 2
    assert _checkout(client, w, items=dup).status_code == 422
    assert _checkout(client, w, address="short").status_code == 422
    assert _checkout(client, w, address="12 Allen Ave\x07 Ikeja").status_code == 422
    # not sold by this pharmacy
    assert _checkout(client, w, pharmacy=w["b"]).status_code == 400
    # below the N2,000 minimum
    tiny = [{"medicine_id": w["otc"].id, "quantity": 1}]
    w["inv_otc"].price_kobo = 100000
    db.commit()
    r = _checkout(client, w, items=tiny)
    assert r.status_code == 422 and "Minimum order" in r.json()["detail"]
    assert _stock(db, w["inv_otc"]) == 10


def test_quantity_caps(client, db, w):
    r = _checkout(client, w, items=[{"medicine_id": w["otc"].id, "quantity": config.MAX_LINE_QUANTITY + 1}])
    assert r.status_code == 422


def test_inactive_or_unavailable_items_cannot_be_bought(client, db, w):
    w["otc"].is_active = False
    db.commit()
    assert _checkout(client, w).status_code == 400
    w["otc"].is_active = True
    w["inv_otc"].is_available = False
    db.commit()
    assert _checkout(client, w).status_code == 400


def test_only_patients_can_checkout(client, w):
    for u in (w["ph"], w["courier"], w["admin"]):
        assert _checkout(client, w, user=u).status_code == 403
    assert client.post("/orders/checkout", json={}).status_code == 401


# ---- stock ----

def test_insufficient_stock_409_and_nothing_reserved(client, db, w):
    items = [{"medicine_id": w["otc"].id, "quantity": 2}, {"medicine_id": w["rx"].id, "quantity": 11}]
    r = _checkout(client, w, items=items)
    assert r.status_code == 409 and "Amoxicillin" in r.json()["detail"]
    assert _stock(db, w["inv_otc"]) == 10 and _stock(db, w["inv_rx"]) == 10
    assert db.query(Order).count() == 0


def test_last_unit_cannot_be_sold_twice(client, db, w):
    w["inv_otc"].stock_quantity = 2
    db.commit()
    assert _checkout(client, w).status_code == 201
    assert _stock(db, w["inv_otc"]) == 0
    assert _checkout(client, w, user=w["other"]).status_code == 409


def test_unpaid_order_cap_stops_stock_hoarding(client, db, w):
    for _ in range(config.MAX_OPEN_UNPAID_ORDERS):
        assert _checkout(client, w, items=[{"medicine_id": w["otc"].id, "quantity": 2}]).status_code == 201
    assert _checkout(client, w).status_code == 429
    assert _checkout(client, w, user=w["other"]).status_code == 201


# ---- visibility ----

def test_who_sees_what(client, db, w):
    oid = _checkout(client, w).json()["id"]
    patient = client.get(f"/orders/{oid}", headers=_h(w["patient"])).json()
    assert patient["delivery_address"] == ADDRESS and patient["total_kobo"]
    assert patient["commission_kobo"] is None and patient["pharmacy_payout_kobo"] is None

    pharmacist = client.get(f"/orders/{oid}", headers=_h(w["ph"])).json()
    assert pharmacist["delivery_address"] is None          # address hidden from the pharmacy
    assert pharmacist["items"] and pharmacist["pharmacy_payout_kobo"] == 279000
    assert pharmacist["commission_kobo"] is None and pharmacist["total_kobo"] is None

    admin = client.get(f"/orders/{oid}", headers=_h(w["admin"])).json()
    assert admin["delivery_address"] == ADDRESS and admin["commission_kobo"] == 21000

    assert client.get(f"/orders/{oid}", headers=_h(w["other"])).status_code == 404
    assert client.get(f"/orders/{oid}", headers=_h(w["ph_b"])).status_code == 404


def test_courier_never_sees_address_before_accepting_or_medicines_ever(client, db, w):
    oid = _checkout(client, w).json()["id"]
    order = db.get(Order, oid)
    order.status = "ready_for_delivery"
    db.commit()
    job = client.get(f"/orders/{oid}", headers=_h(w["courier"])).json()
    assert job["delivery_address"] is None and job["items"] is None
    assert job["medicine_name"] == "Medicine order" and job["total_kobo"] is None
    assert client.post(f"/orders/{oid}/accept", headers=_h(w["courier"])).json()["delivery_address"] == ADDRESS
    again = client.get(f"/orders/{oid}", headers=_h(w["courier"])).json()
    assert again["items"] is None and again["medicine_name"] == "Medicine order"
    # a different courier cannot see it any more
    other = _courier(db, "co2@x.com")
    assert client.get(f"/orders/{oid}", headers=_h(other)).status_code == 404


def test_order_lists_apply_the_same_masking(client, db, w):
    _checkout(client, w)
    row = client.get("/orders", headers=_h(w["ph"])).json()[0]
    assert row["delivery_address"] is None and row["items"]


def test_admin_detail_includes_money_and_address(client, db, w):
    oid = _checkout(client, w).json()["id"]
    body = client.get(f"/admin/orders/{oid}", headers=_h(w["admin"])).json()
    assert body["delivery_address"] == ADDRESS and body["commission_kobo"] == 21000


# ---- payment rules ----

def _pay(client, w, oid, **body):
    return client.post(f"/payments/orders/{oid}", headers=_h(w["patient"]), json=body)


def test_payment_amount_is_the_server_total(client, db, w):
    oid = _checkout(client, w).json()["id"]
    r = _pay(client, w, oid)
    assert r.status_code == 201 and r.json()["amount_kobo"] == 379990


def test_client_cannot_underpay(client, db, w):
    oid = _checkout(client, w).json()["id"]
    r = _pay(client, w, oid, amount=1)
    assert r.status_code == 400 and "does not match" in r.json()["detail"]
    assert db.query(Payment).count() == 0


def test_prescription_order_cannot_be_paid_until_approved(client, db, w):
    r = _checkout(client, w, items=[{"medicine_id": w["rx"].id, "quantity": 2}])
    body = r.json()
    assert body["prescription_required"] and body["prescription_review"] == "pending"
    assert body["payment_allowed"] is False
    oid = body["id"]
    r = _pay(client, w, oid)
    assert r.status_code == 409 and r.json()["detail"] == "Prescription review required"
    # initialisation is gated too
    assert client.post(f"/payments/orders/{oid}/initialize", headers=_h(w["patient"])).status_code in (404, 409)

    rx = client.post("/prescriptions", headers=_h(w["patient"]),
                     json={"order_id": oid, "document_reference": "docs/x.pdf"}).json()
    assert _pay(client, w, oid).status_code == 409           # uploaded but not reviewed
    ok = client.post(f"/prescriptions/{rx['id']}/review", headers=_h(w["ph"]),
                     json={"status": "approved"})
    assert ok.status_code == 200
    body = client.get(f"/orders/{oid}", headers=_h(w["patient"])).json()
    assert body["prescription_review"] == "approved" and body["payment_allowed"] is True
    assert _pay(client, w, oid).status_code == 201


def test_one_otc_item_does_not_unlock_a_prescription_cart(client, db, w):
    items = [{"medicine_id": w["otc"].id, "quantity": 2}, {"medicine_id": w["rx"].id, "quantity": 2}]
    body = _checkout(client, w, items=items).json()
    assert body["prescription_required"] is True and body["payment_allowed"] is False


def test_rejected_prescription_cancels_order_and_restores_stock(client, db, w):
    oid = _checkout(client, w, items=[{"medicine_id": w["rx"].id, "quantity": 3}]).json()["id"]
    assert _stock(db, w["inv_rx"]) == 7
    rx = client.post("/prescriptions", headers=_h(w["patient"]),
                     json={"order_id": oid, "document_reference": "docs/x.pdf"}).json()
    client.post(f"/prescriptions/{rx['id']}/review", headers=_h(w["ph"]),
                json={"status": "rejected", "review_notes": "illegible"})
    assert db.get(Order, oid).status == "rejected"
    assert _stock(db, w["inv_rx"]) == 10
    assert _pay(client, w, oid).status_code == 409


def test_cancelled_order_cannot_be_paid(client, db, w):
    oid = _checkout(client, w).json()["id"]
    client.post(f"/orders/{oid}/transition", headers=_h(w["patient"]), json={"status": "rejected"})
    assert _pay(client, w, oid).status_code == 409


def test_legacy_unpriced_orders_follow_the_launch_switch(client, db, w, monkeypatch):
    order = Order(patient_id=w["patient"].id, pharmacy_id=w["a"].id, medicine_name="Panadol", quantity=1)
    db.add(order)
    db.commit()
    assert _pay(client, w, order.id, amount=500).status_code == 201     # default: still allowed
    db.query(Payment).delete()
    db.commit()
    monkeypatch.setattr(config, "ALLOW_LEGACY_UNPRICED_PAYMENTS", False)
    r = _pay(client, w, order.id, amount=500)
    assert r.status_code == 409 and "no price" in r.json()["detail"]


# ---- processing needs payment; cancellations restore stock ----

def _mark_paid(db, oid, patient):
    order = db.get(Order, oid)
    db.add(Payment(order_id=oid, patient_id=patient.id, amount_kobo=order.total_kobo,
                   status="successful", provider="paystack", provider_reference=f"ref{oid}"))
    db.commit()


def test_pharmacist_cannot_process_an_unpaid_catalog_order(client, db, w):
    oid = _checkout(client, w).json()["id"]
    r = client.post(f"/orders/{oid}/review", headers=_h(w["ph"]), json={"status": "processing"})
    assert r.status_code == 409 and r.json()["detail"] == "Payment required"
    _mark_paid(db, oid, w["patient"])
    r = client.post(f"/orders/{oid}/review", headers=_h(w["ph"]), json={"status": "processing"})
    assert r.status_code == 200 and r.json()["status"] == "processing"


def test_patient_cannot_push_own_order_to_processing(client, db, w):
    oid = _checkout(client, w).json()["id"]
    _mark_paid(db, oid, w["patient"])
    r = client.post(f"/orders/{oid}/transition", headers=_h(w["patient"]), json={"status": "processing"})
    assert r.status_code == 400
    assert db.get(Order, oid).status == "pending"


def test_patient_cancel_restores_stock_but_paid_orders_are_locked(client, db, w):
    oid = _checkout(client, w).json()["id"]
    assert _stock(db, w["inv_otc"]) == 8
    r = client.post(f"/orders/{oid}/transition", headers=_h(w["patient"]), json={"status": "rejected"})
    assert r.status_code == 200 and _stock(db, w["inv_otc"]) == 10
    # cancelling twice cannot release stock twice
    client.post(f"/orders/{oid}/transition", headers=_h(w["patient"]), json={"status": "rejected"})
    assert _stock(db, w["inv_otc"]) == 10

    paid = _checkout(client, w).json()["id"]
    _mark_paid(db, paid, w["patient"])
    r = client.post(f"/orders/{paid}/transition", headers=_h(w["patient"]), json={"status": "rejected"})
    assert r.status_code == 409 and db.get(Order, paid).status == "pending"


def test_pharmacist_rejection_restores_stock(client, db, w):
    oid = _checkout(client, w).json()["id"]
    r = client.post(f"/orders/{oid}/review", headers=_h(w["ph"]), json={"status": "rejected"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert _stock(db, w["inv_otc"]) == 10


def test_catalog_orders_cannot_be_edited_or_deleted(client, db, w):
    oid = _checkout(client, w).json()["id"]
    put = client.put(f"/orders/{oid}", headers=_h(w["patient"]),
                     json={"medicine_name": "Free", "quantity": 1, "pharmacy_id": w["a"].id})
    assert put.status_code == 409
    assert client.delete(f"/orders/{oid}", headers=_h(w["patient"])).status_code == 409
    assert db.query(OrderItem).filter_by(order_id=oid).count() == 1


# ---- expiry ----

def _later(minutes):
    return datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=minutes)


def test_unapproved_prescription_order_expires_and_frees_stock(client, db, w):
    oid = _checkout(client, w, items=[{"medicine_id": w["rx"].id, "quantity": 2}]).json()["id"]
    assert expire_stale_orders(db, _later(config.ORDER_APPROVAL_EXPIRY_MINUTES - 5)) == 0
    assert expire_stale_orders(db, _later(config.ORDER_APPROVAL_EXPIRY_MINUTES + 5)) == 1
    assert db.get(Order, oid).status == "rejected" and _stock(db, w["inv_rx"]) == 10


def test_approved_but_unpaid_expires_on_the_payment_window(client, db, w):
    oid = _checkout(client, w, items=[{"medicine_id": w["rx"].id, "quantity": 2}]).json()["id"]
    rx = client.post("/prescriptions", headers=_h(w["patient"]),
                     json={"order_id": oid, "document_reference": "docs/x.pdf"}).json()
    client.post(f"/prescriptions/{rx['id']}/review", headers=_h(w["ph"]), json={"status": "approved"})
    assert expire_stale_orders(db, _later(config.ORDER_PAYMENT_EXPIRY_MINUTES - 5)) == 0
    assert expire_stale_orders(db, _later(config.ORDER_PAYMENT_EXPIRY_MINUTES + 5)) == 1


def test_paid_and_in_flight_orders_are_never_expired(client, db, w):
    paid = _checkout(client, w).json()["id"]
    _mark_paid(db, paid, w["patient"])
    inflight = _checkout(client, w).json()["id"]
    recent = _later(config.ORDER_PAYMENT_EXPIRY_MINUTES)   # sent to Paystack 5 minutes before "now"
    db.add(Payment(order_id=inflight, patient_id=w["patient"].id, amount_kobo=1, status="pending",
                   provider="paystack", provider_reference="inflight", updated_at=recent))
    db.commit()
    assert expire_stale_orders(db, _later(config.ORDER_PAYMENT_EXPIRY_MINUTES + 5)) == 0
    assert {db.get(Order, paid).status, db.get(Order, inflight).status} == {"pending"}


def test_expiry_runs_at_checkout_and_via_admin_endpoint(client, db, w):
    old = _checkout(client, w).json()["id"]
    db.get(Order, old).created_at = _later(-(config.ORDER_PAYMENT_EXPIRY_MINUTES + 10))
    db.commit()
    assert client.post("/admin/orders/expire-stale", headers=_h(w["patient"])).status_code == 403
    assert client.post("/admin/orders/expire-stale", headers=_h(w["admin"])).json() == {"expired": 1}
    assert db.get(Order, old).status == "rejected"


def test_stale_in_flight_payment_does_not_block_expiry(client, db, w):
    oid = _checkout(client, w).json()["id"]
    db.add(Payment(order_id=oid, patient_id=w["patient"].id, amount_kobo=1, status="pending",
                   provider="paystack", provider_reference="stale"))
    db.commit()
    assert expire_stale_orders(db, _later(config.ORDER_PAYMENT_EXPIRY_MINUTES + 60)) == 1
