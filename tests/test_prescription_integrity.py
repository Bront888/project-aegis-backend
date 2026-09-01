from datetime import date

from app.models import User, Order, Pharmacy, Prescription, PharmacistProfile
from app.security import create_access_token


def _create_patient(db, email, phone):
    patient = User(
        full_name="Integrity Patient",
        email=email,
        phone_number=phone,
        hashed_password="hashed",
        role="patient",
    )
    db.add(patient)
    db.flush()
    return patient


def _create_pharmacy(db):
    pharmacy = Pharmacy(name="Integrity Pharmacy", city="Lagos")
    db.add(pharmacy)
    db.flush()
    return pharmacy


def _create_order(db, patient, pharmacy, medicine_name="Amoxicillin"):
    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name=medicine_name,
        quantity=1,
        prescription_required=True,
    )
    db.add(order)
    db.flush()
    return order


def test_patient_cannot_submit_prescription_for_another_patients_order(client, db):
    patient_a = _create_patient(db, "integrity-a@example.com", "08000000201")
    patient_b = _create_patient(db, "integrity-b@example.com", "08000000202")
    pharmacy = _create_pharmacy(db)
    order_b = _create_order(db, patient_b, pharmacy)
    db.commit()

    token = create_access_token({"sub": patient_a.email, "role": patient_a.role})

    response = client.post(
        "/prescriptions",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "order_id": order_b.id,
            "document_reference": "prescriptions/wrong-owner.pdf",
        },
    )

    assert response.status_code == 404


def test_prescription_cannot_be_used_to_process_another_order(client, db):
    patient = _create_patient(db, "integrity-c@example.com", "08000000203")
    pharmacy = _create_pharmacy(db)
    order_a = _create_order(db, patient, pharmacy, "Medicine A")
    order_b = _create_order(db, patient, pharmacy, "Medicine B")

    prescription = Prescription(
        patient_id=patient.id,
        order_id=order_a.id,
        document_reference="prescriptions/order-a.pdf",
        status="approved",
    )
    db.add(prescription)

    pharmacist = _create_patient(db, "integrity-pharmacist@example.com", "08000000204")
    pharmacist.role = "pharmacist"
    pharmacist.pharmacy_id = pharmacy.id
    db.flush()

    profile = PharmacistProfile(
        user_id=pharmacist.id,
        pcn_number="PCN-INTEGRITY-001",
        license_number="LIC-INTEGRITY-001",
        license_expiry_date=date(2030, 1, 1),
        professional_document="documents/integrity.pdf",
        government_id_type="NIN",
        government_id_number="NIN-INTEGRITY-001",
        government_id_document="documents/integrity-nin.pdf",
        pharmacy_id=pharmacy.id,
        professional_position="Pharmacist",
        emergency_contact_name="Integrity Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000205",
        verification_status="verified",
    )
    db.add(profile)
    db.commit()

    token = create_access_token({"sub": pharmacist.email, "role": pharmacist.role})

    response = client.post(
        f"/orders/{order_b.id}/review",
        headers={"Authorization": f"Bearer {token}"},
        json={"status": "processing"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Approved prescription is required before order processing"
    )

    db.refresh(order_b)
    assert order_b.status == "pending"
    assert prescription.order_id == order_a.id
