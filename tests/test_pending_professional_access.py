from datetime import date

import pytest

from app.models import CourierProfile, Order, PharmacistProfile, Pharmacy, User
from app.security import create_access_token, hash_password


def _headers(email, role):
    return {"Authorization": f"Bearer {create_access_token({'sub': email, 'role': role})}"}


@pytest.fixture
def world(db):
    pharmacy = Pharmacy(name="P", city="Lagos")
    patient = User(full_name="Pat", email="pat@x.com", phone_number="1",
                   hashed_password=hash_password("x"), role="patient")
    db.add_all([pharmacy, patient])
    db.commit()
    order = Order(patient_id=patient.id, pharmacy_id=pharmacy.id,
                  medicine_name="Secret Medicine", quantity=1, status="ready_for_delivery")
    db.add(order)
    db.commit()
    return pharmacy, patient, order


def _pharmacist(db, pharmacy, status):
    user = User(full_name="Ph", email=f"ph-{status}@x.com", phone_number=f"ph-{status}",
                hashed_password=hash_password("x"), role="pharmacist", pharmacy_id=pharmacy.id)
    db.add(user)
    db.commit()
    db.add(PharmacistProfile(
        user_id=user.id, pcn_number=f"pcn-{status}", license_number=f"lic-{status}",
        license_expiry_date=date(2030, 1, 1), professional_document="d",
        government_id_type="NIN", government_id_number="1", government_id_document="d",
        pharmacy_id=pharmacy.id, professional_position="Pharmacist",
        emergency_contact_name="e", emergency_contact_relationship="r",
        emergency_contact_phone="p", verification_status=status))
    db.commit()
    return user


def _courier(db, status):
    user = User(full_name="Co", email=f"co-{status}@x.com", phone_number=f"co-{status}",
                hashed_password=hash_password("x"), role="courier")
    db.add(user)
    db.commit()
    db.add(CourierProfile(
        user_id=user.id, government_id_type="NIN", government_id_number="1",
        government_id_document="d", profile_document="d", vehicle_type="bike",
        vehicle_registration_number="v", driver_license_number=f"dl-{status}",
        driver_license_expiry_date=date(2030, 1, 1), driver_license_document="d",
        delivery_coverage_area="Lagos", emergency_contact_name="e",
        emergency_contact_relationship="r", emergency_contact_phone="p",
        verification_status=status))
    db.commit()
    return user


@pytest.mark.parametrize("status", ["pending", "rejected"])
def test_unverified_pharmacist_cannot_see_orders(client, db, world, status):
    pharmacy, _, order = world
    user = _pharmacist(db, pharmacy, status)
    h = _headers(user.email, "pharmacist")
    assert client.get("/orders", headers=h).status_code == 403
    assert client.get(f"/orders/{order.id}", headers=h).status_code == 403
    assert client.get(f"/prescriptions/order/{order.id}", headers=h).status_code == 403
    assert client.get(f"/payments/orders/{order.id}", headers=h).status_code == 403


@pytest.mark.parametrize("status", ["pending", "rejected"])
def test_unverified_courier_cannot_see_available_orders(client, db, world, status):
    user = _courier(db, status)
    h = _headers(user.email, "courier")
    assert client.get("/orders", headers=h).status_code == 403


def test_verified_pharmacist_sees_their_pharmacy_orders(client, db, world):
    pharmacy, _, _ = world
    user = _pharmacist(db, pharmacy, "verified")
    response = client.get("/orders", headers=_headers(user.email, "pharmacist"))
    assert response.status_code == 200 and len(response.json()) == 1


def test_verified_courier_sees_available_orders(client, db, world):
    user = _courier(db, "verified")
    response = client.get("/orders", headers=_headers(user.email, "courier"))
    assert response.status_code == 200 and len(response.json()) == 1


def test_patient_unaffected(client, world):
    _, patient, _ = world
    response = client.get("/orders", headers=_headers(patient.email, "patient"))
    assert response.status_code == 200 and len(response.json()) == 1


@pytest.mark.parametrize("role,maker", [("pharmacist", "ph"), ("courier", "co")])
def test_pending_professional_can_still_read_own_status(client, db, world, role, maker):
    pharmacy, _, _ = world
    user = _pharmacist(db, pharmacy, "pending") if maker == "ph" else _courier(db, "pending")
    me = client.get("/users/me", headers=_headers(user.email, role))
    assert me.status_code == 200 and me.json()["verification_status"] == "pending"
