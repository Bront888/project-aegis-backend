from app.models import PharmacistProfile, Pharmacy, User
from app.security import hash_password


def _admin(db):
    admin = User(
        full_name="Admin",
        email="admin-pharmacy@example.com",
        phone_number="08000000991",
        hashed_password=hash_password("AdminPass123!"),
        role="admin",
    )
    db.add(admin)
    db.commit()
    return admin


def _headers(client):
    response = client.post(
        "/users/login",
        json={
            "email": "admin-pharmacy@example.com",
            "password": "AdminPass123!",
            "role": "admin",
        },
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_admin_can_view_pharmacists_associated_with_pharmacy(client, db):
    _admin(db)

    pharmacy = Pharmacy(name="OSBRONT Pharmacy", city="Lagos")
    db.add(pharmacy)
    db.flush()

    pharmacist = User(
        full_name="Associated Pharmacist",
        email="associated-pharmacist@example.com",
        phone_number="08000000992",
        hashed_password=hash_password("PharmacistPass123!"),
        role="pharmacist",
        pharmacy_id=pharmacy.id,
    )
    db.add(pharmacist)
    db.flush()

    db.add(
        PharmacistProfile(
            user_id=pharmacist.id,
            pcn_number="PCN-ADMIN-PHARMACY-001",
            license_number="LIC-ADMIN-PHARMACY-001",
            license_expiry_date=__import__("datetime").date(2030, 1, 1),
            professional_document="professional.pdf",
            government_id_type="NIN",
            government_id_number="NIN-ADMIN-PHARMACY-001",
            government_id_document="nin.pdf",
            pharmacy_id=pharmacy.id,
            professional_position="Pharmacist",
            emergency_contact_name="Emergency Contact",
            emergency_contact_relationship="Sibling",
            emergency_contact_phone="08000000993",
            verification_status="verified",
        )
    )
    db.commit()

    response = client.get(
        f"/admin/pharmacies/{pharmacy.id}",
        headers=_headers(client),
    )

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == pharmacy.id
    assert len(data["pharmacists"]) == 1
    assert data["pharmacists"][0]["user_id"] == pharmacist.id
    assert data["pharmacists"][0]["verification_status"] == "verified"


def test_admin_pharmacy_detail_returns_404_for_unknown_pharmacy(client, db):
    _admin(db)

    response = client.get(
        "/admin/pharmacies/999999",
        headers=_headers(client),
    )

    assert response.status_code == 404


def test_admin_can_update_pharmacy(client, db):
    _admin(db)

    pharmacy = Pharmacy(name="Old Pharmacy", city="Lagos")
    db.add(pharmacy)
    db.commit()

    response = client.put(
        f"/admin/pharmacies/{pharmacy.id}",
        headers=_headers(client),
        json={"name": "Updated Pharmacy", "city": "Benue"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == pharmacy.id
    assert data["name"] == "Updated Pharmacy"
    assert data["city"] == "Benue"

    db.refresh(pharmacy)
    assert pharmacy.name == "Updated Pharmacy"
    assert pharmacy.city == "Benue"


def test_admin_pharmacy_update_returns_404_for_unknown_pharmacy(client, db):
    _admin(db)

    response = client.put(
        "/admin/pharmacies/999999",
        headers=_headers(client),
        json={"name": "Updated Pharmacy", "city": "Lagos"},
    )

    assert response.status_code == 404
