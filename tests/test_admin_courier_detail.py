from datetime import date

from app.models import CourierProfile, Order, Pharmacy, ProfessionalVerificationAudit, User
from app.security import create_access_token


def _admin(db):
    user = User(
        full_name="Courier Detail Admin",
        email="courier-detail-admin@example.com",
        phone_number="08000000980",
        hashed_password="hashed",
        role="admin",
    )
    db.add(user)
    db.flush()
    return user


def _courier(db, *, email="detail-courier@example.com", status="verified"):
    user = User(
        full_name="Detail Courier",
        email=email,
        phone_number="08000000981",
        hashed_password="hashed",
        role="courier",
    )
    db.add(user)
    db.flush()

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
        emergency_contact_phone=f"0800000{user.id:04d}",
        verification_status=status,
    )
    db.add(profile)
    db.flush()
    return user, profile


def _token(user):
    return create_access_token({"sub": user.email, "role": user.role})


def test_admin_can_view_courier_operational_detail(client, db):
    admin = _admin(db)
    courier, _ = _courier(db)

    patient = User(
        full_name="Detail Patient",
        email="detail-patient@example.com",
        phone_number="08000000982",
        hashed_password="hashed",
        role="patient",
    )
    pharmacy = Pharmacy(name="Detail Pharmacy", city="Lagos")
    db.add_all([patient, pharmacy])
    db.flush()

    active_order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=courier.id,
        medicine_name="Amoxicillin",
        quantity=2,
        status="out_for_delivery",
    )
    ready_order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=courier.id,
        medicine_name="Paracetamol",
        quantity=1,
        status="ready_for_delivery",
    )
    delivered_order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=courier.id,
        medicine_name="Ibuprofen",
        quantity=1,
        status="delivered",
    )
    db.add_all([active_order, ready_order, delivered_order])

    db.add(
        ProfessionalVerificationAudit(
            professional_user_id=courier.id,
            professional_role="courier",
            previous_status="pending",
            new_status="verified",
            performed_by=admin.id,
            rejection_reason=None,
        )
    )
    db.commit()

    response = client.get(
        f"/admin/verifications/couriers/{courier.id}/operations",
        headers={"Authorization": f"Bearer {_token(admin)}"},
    )

    assert response.status_code == 200
    data = response.json()

    assert data["user_id"] == courier.id
    assert data["full_name"] == "Detail Courier"
    assert data["vehicle_registration_number"].startswith("REG-")
    assert data["active_order_count"] == 2
    assert data["verification_history"][0]["new_status"] == "verified"
    assert {item["id"] for item in data["active_orders"]} == {
        active_order.id,
        ready_order.id,
    }


def test_non_admin_cannot_view_courier_operational_detail(client, db):
    patient = User(
        full_name="Detail Access Patient",
        email="detail-access-patient@example.com",
        phone_number="08000000983",
        hashed_password="hashed",
        role="patient",
    )
    db.add(patient)
    db.commit()

    response = client.get(
        "/admin/verifications/couriers/999/operations",
        headers={"Authorization": f"Bearer {_token(patient)}"},
    )

    assert response.status_code == 403


def test_unknown_courier_operational_detail_returns_404(client, db):
    admin = _admin(db)
    db.commit()

    response = client.get(
        "/admin/verifications/couriers/999999/operations",
        headers={"Authorization": f"Bearer {_token(admin)}"},
    )

    assert response.status_code == 404
