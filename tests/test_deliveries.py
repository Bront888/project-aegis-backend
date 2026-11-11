"""Delivery code, failed delivery, courier balance, monthly payout, admin dispatch (#3 s5 to s7)."""
from datetime import date, datetime, timedelta, timezone

import pytest

from app import deliveries
from app.models import (
    AdminAuditLog, CourierLedgerEntry, CourierProfile, Medicine, Order, PharmacistProfile,
    Pharmacy, PharmacyInventory, User,
)
from app.security import create_access_token, hash_password


def h(u):
    return {"Authorization": f"Bearer {create_access_token({'sub': u.email, 'role': u.role})}"}


def mk_user(db, role, email, **kw):
    u = User(full_name=kw.pop("name", role.title()), email=email, phone_number=email,
             hashed_password=hash_password("x"), role=role, **kw)
    db.add(u)
    db.commit()
    return u


def mk_courier(db, email, status="verified"):
    u = mk_user(db, "courier", email, name="Emeka Eze")
    db.add(CourierProfile(
        user_id=u.id, government_id_type="NIN", government_id_number="1", government_id_document="d",
        profile_document="d", vehicle_type="bike", vehicle_registration_number="v",
        driver_license_number=email, driver_license_expiry_date=date(2030, 1, 1),
        driver_license_document="d", delivery_coverage_area="Otukpo", emergency_contact_name="e",
        emergency_contact_relationship="r", emergency_contact_phone="p", verification_status=status))
    db.commit()
    return u


@pytest.fixture
def w(client, db):
    ph = Pharmacy(name="Alpha", city="Otukpo")
    db.add(ph)
    db.commit()
    pharmacist = mk_user(db, "pharmacist", "ph@x.com", pharmacy_id=ph.id)
    db.add(PharmacistProfile(
        user_id=pharmacist.id, pcn_number="p", license_number="l", license_expiry_date=date(2030, 1, 1),
        professional_document="d", government_id_type="NIN", government_id_number="1",
        government_id_document="d", pharmacy_id=ph.id, professional_position="P",
        emergency_contact_name="e", emergency_contact_relationship="r", emergency_contact_phone="p",
        verification_status="verified"))
    med = Medicine(name="Vitamin C", strength="500mg", dosage_form="Tablet", requires_prescription=False)
    db.add(med)
    db.commit()
    db.add(PharmacyInventory(pharmacy_id=ph.id, medicine_id=med.id, price_kobo=150000, stock_quantity=99,
                             is_available=True))
    db.commit()
    patient = mk_user(db, "patient", "pat@x.com")
    return dict(ph=ph, pharmacist=pharmacist, med=med, patient=patient,
                courier=mk_courier(db, "c1@x.com"), other=mk_courier(db, "c2@x.com"),
                pending_courier=mk_courier(db, "c3@x.com", status="pending"),
                admin=mk_user(db, "admin", "admin@x.com"))


def new_order(client, db, w, status="out_for_delivery", courier="courier"):
    r = client.post("/orders/checkout", headers=h(w["patient"]), json={
        "pharmacy_id": w["ph"].id, "delivery_address": "12 Hospital Road, Otukpo",
        "items": [{"medicine_id": w["med"].id, "quantity": 2}]})
    assert r.status_code == 201, r.text
    order = db.get(Order, r.json()["id"])
    order.status = status
    order.courier_id = w[courier].id if courier else None
    db.commit()
    return order


def code_of(order):
    return deliveries.delivery_code(order)


# ---------- the code ----------

def test_code_is_only_shown_to_the_patient(client, db, w):
    order = new_order(client, db, w)
    code = code_of(order)
    assert len(code) == 4 and code.isdigit()
    assert client.get(f"/orders/{order.id}", headers=h(w["patient"])).json()["delivery_code"] == code
    for u in (w["courier"], w["pharmacist"], w["admin"]):
        r = client.get(f"/orders/{order.id}", headers=h(u))
        assert r.json().get("delivery_code") is None
    assert client.get(f"/admin/orders/{order.id}", headers=h(w["admin"])).json().get("delivery_code") is None
    # not shown before the order is being prepared
    pend = new_order(client, db, w, status="pending", courier=None)
    assert client.get(f"/orders/{pend.id}", headers=h(w["patient"])).json()["delivery_code"] is None
    # the code is never stored
    assert code not in (order.delivery_code_salt or "")


def test_complete_needs_the_right_code(client, db, w):
    order = new_order(client, db, w)
    url = f"/orders/{order.id}/complete-delivery"
    assert client.post(url, headers=h(w["courier"])).status_code == 400
    wrong = "0000" if code_of(order) != "0000" else "1111"
    assert client.post(url, headers=h(w["courier"]), json={"delivery_code": wrong}).status_code == 400
    assert client.post(url, headers=h(w["other"]), json={"delivery_code": code_of(order)}).status_code == 404
    r = client.post(url, headers=h(w["courier"]), json={"delivery_code": code_of(order)})
    assert r.status_code == 200 and r.json()["status"] == "delivered"
    # single use
    assert client.post(url, headers=h(w["courier"]), json={"delivery_code": code_of(order)}).status_code == 409
    db.expire_all()
    entries = db.query(CourierLedgerEntry).filter_by(courier_id=w["courier"].id).all()
    assert [(e.entry_type, e.amount_kobo) for e in entries] == [("earning", db.get(Order, order.id).courier_payout_kobo)]


def test_five_wrong_codes_lock_the_order(client, db, w):
    order = new_order(client, db, w)
    url = f"/orders/{order.id}/complete-delivery"
    wrong = "0000" if code_of(order) != "0000" else "1111"
    codes = [client.post(url, headers=h(w["courier"]), json={"delivery_code": wrong}).status_code for _ in range(5)]
    assert codes == [400, 400, 400, 400, 409]
    assert client.post(url, headers=h(w["courier"]), json={"delivery_code": code_of(order)}).status_code == 409
    assert client.post(f"/admin/orders/{order.id}/unlock-delivery-code", headers=h(w["admin"])).status_code == 200
    assert client.post(url, headers=h(w["courier"]), json={"delivery_code": code_of(order)}).status_code == 200


def test_legacy_order_completes_without_a_code(client, db, w):
    order = Order(patient_id=w["patient"].id, pharmacy_id=w["ph"].id, medicine_name="x", quantity=1,
                  status="out_for_delivery", courier_id=w["courier"].id, prescription_required=False)
    db.add(order)
    db.commit()
    r = client.post(f"/orders/{order.id}/complete-delivery", headers=h(w["courier"]))
    assert r.status_code == 200 and r.json()["status"] == "delivered"


# ---------- failed delivery ----------

def test_failed_delivery_pays_half(client, db, w):
    order = new_order(client, db, w)
    url = f"/orders/{order.id}/delivery-failed"
    body = {"reason": "no_answer", "note": "Called 3 times", "called_patient": True}
    assert client.post(url, headers=h(w["courier"]), json={**body, "called_patient": False}).status_code == 422
    assert client.post(url, headers=h(w["courier"]), json={**body, "reason": "lazy"}).status_code == 422
    assert client.post(url, headers=h(w["other"]), json=body).status_code == 404
    r = client.post(url, headers=h(w["courier"]), json=body)
    assert r.status_code == 200 and r.json()["status"] == "delivery_failed"
    db.expire_all()
    o = db.get(Order, order.id)
    entry = db.query(CourierLedgerEntry).filter_by(order_id=order.id).one()
    assert entry.entry_type == "failed_delivery" and entry.amount_kobo == o.courier_payout_kobo // 2
    assert client.post(url, headers=h(w["courier"]), json=body).status_code == 409
    assert client.get(f"/orders/{order.id}", headers=h(w["patient"])).json()["delivery_failed_reason"] == "no_answer"
    stats = client.get("/pharmacist/stats", headers=h(w["pharmacist"])).json()
    assert {s["status"]: s["count"] for s in stats["status_breakdown"]}["delivery_failed"] == 1


def test_failed_only_while_out_for_delivery(client, db, w):
    order = new_order(client, db, w, status="ready_for_delivery")
    r = client.post(f"/orders/{order.id}/delivery-failed", headers=h(w["courier"]),
                    json={"reason": "not_home", "called_patient": True})
    assert r.status_code == 409


# ---------- balance and the 28th ----------

def test_balance_and_next_payout_date(client, db, w):
    order = new_order(client, db, w)
    client.post(f"/orders/{order.id}/complete-delivery", headers=h(w["courier"]), json={"delivery_code": code_of(order)})
    body = client.get("/courier/balance", headers=h(w["courier"])).json()
    db.expire_all()
    share = db.get(Order, order.id).courier_payout_kobo
    assert body["balance_kobo"] == share and body["earned_this_month_kobo"] == share
    assert deliveries.next_payout_date(date(2026, 11, 10)) == date(2026, 11, 28)
    assert deliveries.next_payout_date(date(2026, 11, 28)) == date(2026, 11, 28)
    assert deliveries.next_payout_date(date(2026, 12, 29)) == date(2027, 1, 28)
    assert client.get("/courier/balance", headers=h(w["pending_courier"])).status_code == 403


def test_monthly_payout_is_idempotent_and_reduces_the_balance(client, db, w):
    for _ in range(2):
        order = new_order(client, db, w)
        client.post(f"/orders/{order.id}/complete-delivery", headers=h(w["courier"]),
                    json={"delivery_code": code_of(order)})
    month = deliveries.lagos_today().strftime("%Y-%m")
    ah = h(w["admin"])
    report = client.get(f"/admin/payouts/couriers?month={month}", headers=ah).json()
    assert len(report) == 1 and report[0]["deliveries"] == 2 and report[0]["paid"] is False
    amount = report[0]["amount_kobo"]
    url = f"/admin/payouts/couriers/{w['courier'].id}/paid"
    r = client.post(url, headers=ah, json={"month": month, "transfer_reference": "TRF-001"})
    assert r.json() == {"courier_id": w["courier"].id, "month": month, "amount_kobo": amount,
                        "transfer_reference": "TRF-001", "already_recorded": False}
    again = client.post(url, headers=ah, json={"month": month, "transfer_reference": "TRF-002"}).json()
    assert again["already_recorded"] is True and again["transfer_reference"] == "TRF-001"
    assert client.get("/courier/balance", headers=h(w["courier"])).json()["balance_kobo"] == 0
    assert client.get(f"/admin/payouts/couriers?month={month}", headers=ah).json()[0]["paid"] is True
    assert client.post(url, headers=ah, json={"month": "2026-13", "transfer_reference": "TRF"}).status_code == 422
    assert client.post(f"/admin/payouts/couriers/{w['other'].id}/paid", headers=ah,
                       json={"month": month, "transfer_reference": "TRF-9"}).status_code == 409
    assert client.post(url, headers=h(w["courier"]), json={"month": month, "transfer_reference": "x"}).status_code == 403
    assert db.query(AdminAuditLog).filter_by(action="courier_payout.paid").count() == 1


def test_ledger_is_append_only(client, db, w):
    order = new_order(client, db, w)
    client.post(f"/orders/{order.id}/complete-delivery", headers=h(w["courier"]), json={"delivery_code": code_of(order)})
    entry = db.query(CourierLedgerEntry).first()
    entry.amount_kobo = 1
    with pytest.raises(ValueError):
        db.commit()
    db.rollback()


# ---------- admin dispatch ----------

def test_admin_dispatches_on_the_riders_behalf(client, db, w):
    ah = h(w["admin"])
    order = new_order(client, db, w, status="ready_for_delivery", courier=None)
    assert client.post(f"/admin/orders/{order.id}/assign-courier", headers=ah,
                       json={"courier_id": w["pending_courier"].id}).status_code == 422
    assert client.post(f"/admin/orders/{order.id}/assign-courier", headers=ah,
                       json={"courier_id": w["patient"].id}).status_code == 422
    r = client.post(f"/admin/orders/{order.id}/assign-courier", headers=ah, json={"courier_id": w["courier"].id})
    assert r.status_code == 200 and r.json()["courier_id"] == w["courier"].id
    queue = client.get("/admin/dispatch", headers=ah).json()
    assert [q["id"] for q in queue] == [order.id] and "delivery_code" not in queue[0]
    assert client.post(f"/admin/orders/{order.id}/start-delivery", headers=ah).json()["status"] == "out_for_delivery"
    # the assigned rider now sees the address
    assert client.get(f"/orders/{order.id}", headers=h(w["courier"])).json()["delivery_address"]
    r = client.post(f"/admin/orders/{order.id}/complete-delivery", headers=ah, json={"delivery_code": code_of(order)})
    assert r.status_code == 200 and r.json()["status"] == "delivered" and code_of(order) not in r.text
    actions = [e.action for e in db.query(AdminAuditLog).all()]
    for a in ("order.dispatch", "order.start_delivery", "order.complete_delivery"):
        assert a in actions
    assert all(code_of(order) not in (e.details or "") for e in db.query(AdminAuditLog).all())
    earning = db.query(CourierLedgerEntry).filter_by(order_id=order.id).one()
    assert earning.courier_id == w["courier"].id


def test_admin_wrong_codes_count_and_are_audited(client, db, w):
    order = new_order(client, db, w)
    wrong = "0000" if code_of(order) != "0000" else "1111"
    r = client.post(f"/admin/orders/{order.id}/complete-delivery", headers=h(w["admin"]), json={"delivery_code": wrong})
    assert r.status_code == 400
    assert db.query(AdminAuditLog).filter_by(action="order.complete_delivery.failed_code").count() == 1


def test_admin_failed_delivery_and_couriers_list(client, db, w):
    ah = h(w["admin"])
    order = new_order(client, db, w)
    r = client.post(f"/admin/orders/{order.id}/delivery-failed", headers=ah, json={"reason": "wrong_address"})
    assert r.status_code == 200 and r.json()["status"] == "delivery_failed"
    couriers = client.get("/admin/couriers", headers=ah).json()
    assert {c["id"] for c in couriers} == {w["courier"].id, w["other"].id}
    assert all("phone_number" in c for c in couriers)


def test_dispatch_is_admin_only(client, db, w):
    order = new_order(client, db, w, status="ready_for_delivery", courier=None)
    for u in (w["courier"], w["pharmacist"], w["patient"]):
        assert client.post(f"/admin/orders/{order.id}/assign-courier", headers=h(u),
                           json={"courier_id": w["courier"].id}).status_code == 403
        assert client.get("/admin/dispatch", headers=h(u)).status_code == 403
        assert client.get("/admin/couriers", headers=h(u)).status_code == 403


# ---------- rider job board ----------

def test_job_board_shows_town_and_earning_but_not_the_address(client, db, w):
    order = new_order(client, db, w, status="ready_for_delivery", courier=None)
    order.delivery_town = "Otukpo"
    db.commit()
    jobs = client.get("/courier/jobs", headers=h(w["courier"])).json()
    assert len(jobs) == 1
    job = jobs[0]
    assert job["order_id"] == order.id and job["delivery_town"] == "Otukpo"
    assert job["earning_kobo"] == db.get(Order, order.id).courier_payout_kobo
    assert job["pickup"]["name"] == "Alpha"
    text = client.get("/courier/jobs", headers=h(w["courier"])).text
    for secret in ("Hospital Road", "Vitamin C", "pat@x.com", "Patient"):
        assert secret not in text
    assert client.get("/courier/jobs", headers=h(w["pending_courier"])).status_code == 403
    assert client.get("/courier/jobs", headers=h(w["patient"])).status_code == 403


def test_accept_once_then_my_deliveries(client, db, w):
    order = new_order(client, db, w, status="ready_for_delivery", courier=None)
    assert client.post(f"/orders/{order.id}/accept", headers=h(w["courier"])).status_code == 200
    r = client.post(f"/orders/{order.id}/accept", headers=h(w["other"]))
    assert r.status_code == 409 and r.json()["detail"] == "Order already has a courier"
    assert client.get("/courier/jobs", headers=h(w["other"])).json() == []
    mine = client.get("/courier/deliveries", headers=h(w["courier"])).json()
    assert [j["order_id"] for j in mine] == [order.id]
    assert client.get("/courier/deliveries", headers=h(w["other"])).json() == []
    assert client.post(f"/orders/{order.id}/start-delivery", headers=h(w["courier"])).json()["status"] == "out_for_delivery"
    assert client.get(f"/orders/{order.id}", headers=h(w["courier"])).json()["delivery_address"]
