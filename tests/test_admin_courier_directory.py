from datetime import date

from app.models import CourierProfile, Order, Pharmacy, User
from app.security import create_access_token


def _admin(db):
    user = User(
        full_name="Courier Admin",
        email="courier-admin@example.com",
        phone_number="08000000970",
        hashed_password="hashed",
        role="admin",
    )
    db.add(user)
    db.flush()
    return user


def _user(db, *, email, phone, role):
    user = User(
        full_name=f"Test {role.title()}",
        email=email,
        phone_number=phone,
        hashed_password="hashed",
        role=role,
    )
    db.add(user)
    db.flush()
    return user


def _courier(db, *, email, phone, status="verified"):
    user = _user(db, email=email, phone=phone, role="courier")
    profile = CourierProfile(
        user_id=user.id,
        government_id_type="NIN",
        government_id_number=f"NIN-{user.id}",
        government_id_document="nin.pdf",
        profile_document="profile.pdf",
        vehicle_type="Motorcycle",
        vehicle_registration_number=f"REG-{user.id}",
        driver_license_number=f"DL-{user.id}",
        driver_license_expiry_date=date(2030, 1, 1),
        driver_license_document="license.pdf",
        delivery_coverage_area="Lagos",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone=f"08000000{user.id:03d}",
        verification_status=status,
    )
    db.add(profile)
    db.flush()
    return user, profile


def _token(user):
    return create_access_token({"sub": user.email, "role": user.role})


def test_admin_can_list_courier_directory_with_active_order_count(client, db):
    admin = _admin(db)
    courier, _ = _courier(
        db,
        email="directory-courier@example.com",
        phone="08000000971",
    )
    patient = _user(
        db,
        email="directory-patient@example.com",
        phone="08000000972",
        role="patient",
    )
    pharmacy = Pharmacy(name="Courier Directory Pharmacy", city="Lagos")
    db.add(pharmacy)
    db.flush()

    active_order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=courier.id,
        medicine_name="Amoxicillin",
        quantity=1,
        status="out_for_delivery",
    )
    delivered_order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=courier.id,
        medicine_name="Paracetamol",
        quantity=1,
        status="delivered",
    )
    db.add_all([active_order, delivered_order])
    db.commit()

    response = client.get(
        "/admin/verifications/courier-directory",
        headers={"Authorization": f"Bearer {_token(admin)}"},
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "user_id": courier.id,
            "full_name": "Test Courier",
            "email": "directory-courier@example.com",
            "phone_number": "08000000971",
            "vehicle_type": "Motorcycle",
            "delivery_coverage_area": "Lagos",
            "verification_status": "verified",
            "active_order_count": 1,
        }
    ]


def test_admin_courier_directory_includes_pending_and_rejected_couriers(client, db):
    admin = _admin(db)
    _courier(
        db,
        email="pending-courier@example.com",
        phone="08000000973",
        status="pending",
    )
    _courier(
        db,
        email="rejected-courier@example.com",
        phone="08000000974",
        status="rejected",
    )
    db.commit()

    response = client.get(
        "/admin/verifications/courier-directory",
        headers={"Authorization": f"Bearer {_token(admin)}"},
    )

    assert response.status_code == 200
    assert [item["verification_status"] for item in response.json()] == [
        "pending",
        "rejected",
    ]


def test_admin_courier_directory_returns_empty_when_no_couriers(client, db):
    admin = _admin(db)

    response = client.get(
        "/admin/verifications/courier-directory",
        headers={"Authorization": f"Bearer {_token(admin)}"},
    )

    assert response.status_code == 200
    assert response.json() == []


def test_non_admin_cannot_list_courier_directory(client, db):
    patient = _user(
        db,
        email="directory-non-admin@example.com",
        phone="08000000975",
        role="patient",
    )

    response = client.get(
        "/admin/verifications/courier-directory",
        headers={"Authorization": f"Bearer {_token(patient)}"},
    )

    assert response.status_code == 403
