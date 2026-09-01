from datetime import date

from app.models import User, Order, Pharmacy, PharmacistProfile, Prescription
from app.security import create_access_token


def _create_verified_pharmacist_order(db, prescription_required=True):
    patient = User(
        full_name="Safety Patient",
        email="safety-patient@example.com",
        phone_number="08000000101",
        hashed_password="hashed",
        role="patient",
    )

    pharmacy = Pharmacy(
        name="Safety Pharmacy",
        city="Lagos",
    )

    pharmacist = User(
        full_name="Safety Pharmacist",
        email="safety-pharmacist@example.com",
        phone_number="08000000102",
        hashed_password="hashed",
        role="pharmacist",
    )

    db.add_all([patient, pharmacy, pharmacist])
    db.flush()

    pharmacist.pharmacy_id = pharmacy.id

    profile = PharmacistProfile(
        user_id=pharmacist.id,
        pcn_number="PCN-SAFETY-001",
        license_number="LIC-SAFETY-001",
        license_expiry_date=date(2030, 1, 1),
        professional_document="documents/safety-pharmacist.pdf",
        government_id_type="NIN",
        government_id_number="NIN-SAFETY-001",
        government_id_document="documents/safety-nin.pdf",
        pharmacy_id=pharmacy.id,
        professional_position="Pharmacist",
        emergency_contact_name="Safety Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000103",
        verification_status="verified",
    )

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Amoxicillin",
        quantity=1,
        prescription_required=prescription_required,
    )

    db.add_all([profile, order])
    db.commit()
    db.refresh(pharmacist)
    db.refresh(order)

    token = create_access_token({
        "sub": pharmacist.email,
        "role": pharmacist.role,
    })

    return order, pharmacist, token


def test_prescription_required_order_without_prescription_is_blocked(client, db):
    order, _, token = _create_verified_pharmacist_order(db)

    response = client.post(
        f"/orders/{order.id}/review",
        headers={"Authorization": f"Bearer {token}"},
        json={"status": "processing"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Approved prescription is required before order processing"
    )

    db.refresh(order)
    assert order.status == "pending"


def test_prescription_required_order_with_pending_prescription_is_blocked(client, db):
    order, pharmacist, token = _create_verified_pharmacist_order(db)

    prescription = Prescription(
        patient_id=order.patient_id,
        order_id=order.id,
        document_reference="prescriptions/pending.pdf",
        status="pending_review",
    )
    db.add(prescription)
    db.commit()

    response = client.post(
        f"/orders/{order.id}/review",
        headers={"Authorization": f"Bearer {token}"},
        json={"status": "processing"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Approved prescription is required before order processing"
    )

    db.refresh(order)
    assert order.status == "pending"
    assert pharmacist.pharmacy_id == order.pharmacy_id


def test_prescription_required_order_with_rejected_prescription_is_blocked(client, db):
    order, _, token = _create_verified_pharmacist_order(db)

    prescription = Prescription(
        patient_id=order.patient_id,
        order_id=order.id,
        document_reference="prescriptions/rejected.pdf",
        status="rejected",
    )
    db.add(prescription)
    db.commit()

    response = client.post(
        f"/orders/{order.id}/review",
        headers={"Authorization": f"Bearer {token}"},
        json={"status": "processing"},
    )

    assert response.status_code == 409

    db.refresh(order)
    assert order.status == "pending"


def test_prescription_required_order_with_approved_prescription_can_be_processed(client, db):
    order, _, token = _create_verified_pharmacist_order(db)

    prescription = Prescription(
        patient_id=order.patient_id,
        order_id=order.id,
        document_reference="prescriptions/approved.pdf",
        status="approved",
    )
    db.add(prescription)
    db.commit()

    response = client.post(
        f"/orders/{order.id}/review",
        headers={"Authorization": f"Bearer {token}"},
        json={"status": "processing"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "processing"

    db.refresh(order)
    assert order.status == "processing"


def test_non_prescription_order_can_be_processed_without_prescription(client, db):
    order, _, token = _create_verified_pharmacist_order(
        db,
        prescription_required=False,
    )

    response = client.post(
        f"/orders/{order.id}/review",
        headers={"Authorization": f"Bearer {token}"},
        json={"status": "processing"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "processing"

    db.refresh(order)
    assert order.status == "processing"


def test_prescription_gate_only_applies_to_processing(client, db):
    order, _, token = _create_verified_pharmacist_order(db)

    response = client.post(
        f"/orders/{order.id}/review",
        headers={"Authorization": f"Bearer {token}"},
        json={"status": "rejected"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "rejected"

    db.refresh(order)
    assert order.status == "rejected"
