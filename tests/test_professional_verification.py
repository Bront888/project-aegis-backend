from datetime import date

from app.models import Pharmacy, User
from app.security import hash_password


def _create_admin(db):
    admin = User(
        full_name="Platform Admin",
        email="admin@example.com",
        phone_number="08000000000",
        hashed_password=hash_password("AdminPass123!"),
        role="admin",
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)
    return admin


def _admin_headers(client):
    response = client.post(
        "/users/login",
        json={
            "email": "admin@example.com",
            "password": "AdminPass123!",
            "role": "admin",
        },
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _register_pharmacist(client, pharmacy_id, email="pharmacist@example.com"):
    return client.post(
        "/users/register/pharmacist",
        json={
            "full_name": "Test Pharmacist",
            "email": email,
            "phone_number": "08111111111" if email == "pharmacist@example.com" else "08111111112",
            "password": "PharmacistPass123!",
            "date_of_birth": "1995-01-01",
            "residential_address": "Lagos",
            "profile_picture": "profile.jpg",
            "pcn_number": f"PCN-{email}",
            "license_number": f"LIC-{email}",
            "license_expiry_date": "2028-01-01",
            "professional_document": "professional.pdf",
            "government_id_type": "NIN",
            "government_id_number": f"NIN-{email}",
            "government_id_document": "nin.pdf",
            "pharmacy_id": pharmacy_id,
            "professional_position": "Pharmacist",
            "emergency_contact_name": "Emergency Contact",
            "emergency_contact_relationship": "Sibling",
            "emergency_contact_phone": "08222222222",
        },
    )


def test_admin_can_list_and_inspect_pending_pharmacist(client, db):
    pharmacy = Pharmacy(name="Test Pharmacy", city="Lagos")
    db.add(pharmacy)
    db.commit()
    db.refresh(pharmacy)
    _create_admin(db)

    registration = _register_pharmacist(client, pharmacy.id)
    assert registration.status_code == 201
    user_id = registration.json()["id"]

    headers = _admin_headers(client)
    listing = client.get("/admin/verifications/pharmacists", headers=headers)
    assert listing.status_code == 200
    assert listing.json()[0]["user_id"] == user_id
    assert listing.json()[0]["verification_status"] == "pending"

    detail = client.get(f"/admin/verifications/pharmacists/{user_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["pcn_number"].startswith("PCN-")
    assert detail.json()["government_id_document"] == "nin.pdf"


def test_admin_approval_is_audited_and_enables_login(client, db):
    pharmacy = Pharmacy(name="Approval Pharmacy", city="Lagos")
    db.add(pharmacy)
    db.commit()
    db.refresh(pharmacy)
    _create_admin(db)

    registration = _register_pharmacist(client, pharmacy.id)
    user_id = registration.json()["id"]
    headers = _admin_headers(client)

    approval = client.post(
        f"/admin/verifications/pharmacists/{user_id}/approve",
        headers=headers,
    )
    assert approval.status_code == 200
    assert approval.json()["verification_status"] == "verified"

    history = client.get(
        f"/admin/verifications/pharmacists/{user_id}/history",
        headers=headers,
    )
    assert history.status_code == 200
    assert len(history.json()) == 1
    assert history.json()[0]["previous_status"] == "pending"
    assert history.json()[0]["new_status"] == "verified"
    assert history.json()[0]["performed_by"] == db.query(User).filter(User.email == "admin@example.com").one().id

    login = client.post(
        "/users/login",
        json={
            "email": "pharmacist@example.com",
            "password": "PharmacistPass123!",
            "role": "pharmacist",
        },
    )
    assert login.status_code == 200

    second_approval = client.post(
        f"/admin/verifications/pharmacists/{user_id}/approve",
        headers=headers,
    )
    assert second_approval.status_code == 409


def test_admin_rejection_requires_reason_and_is_audited(client, db):
    pharmacy = Pharmacy(name="Rejection Pharmacy", city="Lagos")
    db.add(pharmacy)
    db.commit()
    db.refresh(pharmacy)
    _create_admin(db)

    registration = _register_pharmacist(client, pharmacy.id)
    user_id = registration.json()["id"]
    headers = _admin_headers(client)

    missing_reason = client.post(
        f"/admin/verifications/pharmacists/{user_id}/reject",
        headers=headers,
        json={},
    )
    assert missing_reason.status_code == 422

    rejection = client.post(
        f"/admin/verifications/pharmacists/{user_id}/reject",
        headers=headers,
        json={"rejection_reason": "Submitted professional document could not be validated."},
    )
    assert rejection.status_code == 200
    assert rejection.json()["verification_status"] == "rejected"

    history = client.get(
        f"/admin/verifications/pharmacists/{user_id}/history",
        headers=headers,
    )
    assert history.status_code == 200
    assert history.json()[0]["new_status"] == "rejected"
    assert history.json()[0]["rejection_reason"] == "Submitted professional document could not be validated."


def test_non_admin_cannot_access_verification_endpoints(client, db):
    pharmacy = Pharmacy(name="Access Pharmacy", city="Lagos")
    db.add(pharmacy)
    db.commit()
    db.refresh(pharmacy)

    patient = User(
        full_name="Patient",
        email="patient@example.com",
        phone_number="08333333333",
        hashed_password=hash_password("PatientPass123!"),
        role="patient",
    )
    db.add(patient)
    db.commit()

    login = client.post(
        "/users/login",
        json={
            "email": "patient@example.com",
            "password": "PatientPass123!",
            "role": "patient",
        },
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    response = client.get("/admin/verifications/pharmacists", headers=headers)
    assert response.status_code == 403
