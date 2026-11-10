from datetime import date, datetime, timedelta, timezone

import pytest

from app import config
from app.models import (
    CourierEarning,
    CourierProfile,
    Order,
    Payment,
    PharmacistProfile,
    Pharmacy,
    Prescription,
    User,
)
from app.routers.stats import _local_day
from app.security import create_access_token, hash_password


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _headers(user):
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


def _courier(db, status="verified", email="co@x.com"):
    u = _user(db, "courier", email)
    db.add(CourierProfile(
        user_id=u.id, government_id_type="NIN", government_id_number="1",
        government_id_document="d", profile_document="d", vehicle_type="bike",
        vehicle_registration_number="v", driver_license_number=email + "dl",
        driver_license_expiry_date=date(2030, 1, 1), driver_license_document="d",
        delivery_coverage_area="Lagos", emergency_contact_name="e",
        emergency_contact_relationship="r", emergency_contact_phone="p",
        verification_status=status))
    db.commit()
    return u


@pytest.fixture
def setup(db):
    mine = Pharmacy(name="Mine", city="Lagos")
    other = Pharmacy(name="Other", city="Abuja")
    db.add_all([mine, other])
    db.commit()
    patient = _user(db, "patient", "pat@x.com")
    return mine, other, patient


def _order(db, patient, pharmacy, status="pending", ago=timedelta(0), name="Paracetamol",
           qty=1, rx=False, courier=None):
    when = _now() - ago
    o = Order(patient_id=patient.id, pharmacy_id=pharmacy.id, medicine_name=name, quantity=qty,
              status=status, prescription_required=rx, courier_id=courier.id if courier else None,
              created_at=when, updated_at=when)
    db.add(o)
    db.commit()
    return o


def test_pharmacist_stats_shape_and_gap_filled_days(client, db, setup):
    mine, _, patient = setup
    ph = _pharmacist(db, mine)
    _order(db, patient, mine)
    body = client.get("/pharmacist/stats?days=7", headers=_headers(ph)).json()
    assert body["range_days"] == 7
    assert len(body["orders_per_day"]) == 7 and len(body["revenue_per_day"]) == 7
    assert [s["status"] for s in body["status_breakdown"]] == [
        "pending", "processing", "ready_for_delivery", "out_for_delivery", "delivered", "rejected",
        "delivery_failed"]  # added by #3 section 6
    days = [d["date"] for d in body["orders_per_day"]]
    assert days == sorted(days)
    assert body["orders_per_day"][-1]["orders"] == 1  # today is last


def test_pharmacist_stats_only_counts_own_pharmacy(client, db, setup):
    mine, other, patient = setup
    ph = _pharmacist(db, mine)
    _order(db, patient, mine)
    _order(db, patient, other)
    _order(db, patient, other)
    body = client.get("/pharmacist/stats", headers=_headers(ph)).json()
    assert body["total_orders"] == 1 and body["queue"]["pending"] == 1


def test_pharmacist_stats_respects_range(client, db, setup):
    mine, _, patient = setup
    ph = _pharmacist(db, mine)
    _order(db, patient, mine)
    _order(db, patient, mine, ago=timedelta(days=20))
    assert client.get("/pharmacist/stats?days=7", headers=_headers(ph)).json()["total_orders"] == 1
    assert client.get("/pharmacist/stats?days=30", headers=_headers(ph)).json()["total_orders"] == 2


def test_queue_ignores_range_and_counts_prescriptions(client, db, setup):
    mine, _, patient = setup
    ph = _pharmacist(db, mine)
    old = _order(db, patient, mine, status="pending", ago=timedelta(days=40), rx=True)
    db.add(Prescription(patient_id=patient.id, order_id=old.id, document_reference="docs/a.pdf",
                        status="pending_review"))
    db.commit()
    body = client.get("/pharmacist/stats?days=7", headers=_headers(ph)).json()
    assert body["total_orders"] == 0
    assert body["queue"]["pending"] == 1
    assert body["queue"]["prescriptions_awaiting_review"] == 1


def test_revenue_counts_only_successful_payments_for_own_pharmacy(client, db, setup):
    mine, other, patient = setup
    ph = _pharmacist(db, mine)
    paid = _order(db, patient, mine, status="delivered")
    unpaid = _order(db, patient, mine)
    foreign = _order(db, patient, other, status="delivered")
    for order, status, amount in [(paid, "successful", 250000), (unpaid, "pending", 99900),
                                  (foreign, "successful", 777700)]:
        db.add(Payment(order_id=order.id, patient_id=patient.id, amount_kobo=amount,
                       status=status, updated_at=_now()))
    db.commit()
    body = client.get("/pharmacist/stats", headers=_headers(ph)).json()
    assert body["revenue_kobo"] == 250000
    assert sum(d["amount_kobo"] for d in body["revenue_per_day"]) == 250000


def test_top_medicines_grouped_case_insensitively(client, db, setup):
    mine, _, patient = setup
    ph = _pharmacist(db, mine)
    _order(db, patient, mine, name="Amoxicillin", qty=2)
    _order(db, patient, mine, name="amoxicillin ", qty=3)
    _order(db, patient, mine, name="Ibuprofen", qty=1)
    top = client.get("/pharmacist/stats", headers=_headers(ph)).json()["top_medicines"]
    assert top[0] == {"medicine_name": "Amoxicillin", "orders": 2, "quantity": 5}
    assert top[1]["medicine_name"] == "Ibuprofen"


def test_delivered_series_uses_delivery_day(client, db, setup):
    mine, _, patient = setup
    ph = _pharmacist(db, mine)
    _order(db, patient, mine, status="delivered")
    body = client.get("/pharmacist/stats", headers=_headers(ph)).json()
    assert body["orders_per_day"][-1]["delivered"] == 1


@pytest.mark.parametrize("bad", ["0", "91", "abc"])
def test_days_validated(client, db, setup, bad):
    ph = _pharmacist(db, setup[0])
    assert client.get(f"/pharmacist/stats?days={bad}", headers=_headers(ph)).status_code == 422


@pytest.mark.parametrize("status", ["pending", "rejected"])
def test_unverified_pharmacist_blocked(client, db, setup, status):
    ph = _pharmacist(db, setup[0], status=status)
    assert client.get("/pharmacist/stats", headers=_headers(ph)).status_code == 403


def test_other_roles_blocked_from_pharmacist_stats(client, db, setup):
    _, _, patient = setup
    courier = _courier(db)
    assert client.get("/pharmacist/stats", headers=_headers(patient)).status_code == 403
    assert client.get("/pharmacist/stats", headers=_headers(courier)).status_code == 403
    assert client.get("/pharmacist/stats").status_code == 401


def test_courier_stats(client, db, setup):
    mine, _, patient = setup
    courier = _courier(db)
    other_courier = _courier(db, email="co2@x.com")
    done = _order(db, patient, mine, status="delivered", courier=courier)
    theirs = _order(db, patient, mine, status="delivered", courier=other_courier)
    _order(db, patient, mine, status="out_for_delivery", courier=courier)
    _order(db, patient, mine, status="ready_for_delivery")
    _order(db, patient, mine, status="ready_for_delivery")
    db.add_all([
        CourierEarning(courier_id=courier.id, order_id=done.id, amount_kobo=50000, created_at=_now()),
        CourierEarning(courier_id=other_courier.id, order_id=theirs.id, amount_kobo=50000, created_at=_now()),
    ])
    db.commit()
    body = client.get("/courier/stats", headers=_headers(courier)).json()
    assert body["deliveries"] == 1 and body["earnings_kobo"] == 50000
    assert body["average_earning_kobo"] == 50000
    assert body["active_deliveries"] == 1 and body["available_jobs"] == 2
    assert len(body["deliveries_per_day"]) == 7
    assert body["deliveries_per_day"][-1] == {
        "date": body["deliveries_per_day"][-1]["date"], "deliveries": 1, "earnings_kobo": 50000}


def test_courier_stats_empty_account(client, db, setup):
    courier = _courier(db)
    body = client.get("/courier/stats", headers=_headers(courier)).json()
    assert body["deliveries"] == 0 and body["average_earning_kobo"] == 0


def test_unverified_courier_and_other_roles_blocked(client, db, setup):
    pending = _courier(db, status="pending")
    assert client.get("/courier/stats", headers=_headers(pending)).status_code == 403
    _, _, patient = setup
    assert client.get("/courier/stats", headers=_headers(patient)).status_code == 403


def test_day_bucket_uses_lagos_time(monkeypatch):
    monkeypatch.setattr(config, "STATS_UTC_OFFSET_HOURS", 1)
    # 23:30 UTC on the 1st is already 00:30 on the 2nd in Lagos
    assert _local_day(datetime(2026, 10, 1, 23, 30)) == date(2026, 10, 2)
    assert _local_day(datetime(2026, 10, 1, 22, 30)) == date(2026, 10, 1)
