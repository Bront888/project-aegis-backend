from app.models import User, Order, Pharmacy, Prescription, PrescriptionAudit, PharmacistProfile
from app.security import create_access_token


def _patient(db, email, phone):
    user = User(full_name="Audit Patient", email=email, phone_number=phone, hashed_password="hashed", role="patient")
    db.add(user); db.flush(); return user


def _pharmacy(db, name):
    pharmacy = Pharmacy(name=name, city="Lagos")
    db.add(pharmacy); db.flush(); return pharmacy


def _prescription(db, patient, pharmacy):
    order = Order(patient_id=patient.id, pharmacy_id=pharmacy.id, medicine_name="Amoxicillin", quantity=1, prescription_required=True)
    db.add(order); db.flush()
    prescription = Prescription(patient_id=patient.id, order_id=order.id, document_reference="prescriptions/audit.pdf", status="pending_review")
    db.add(prescription); db.flush()
    db.add(PrescriptionAudit(prescription_id=prescription.id, action="submitted", status="pending_review", performed_by=patient.id, notes=None))
    db.commit(); db.refresh(prescription)
    return prescription


def test_patient_can_view_own_prescription_audit(client, db):
    patient = _patient(db, "audit-patient@example.com", "08000000101")
    pharmacy = _pharmacy(db, "Audit Pharmacy")
    prescription = _prescription(db, patient, pharmacy)
    token = create_access_token({"sub": patient.email, "role": patient.role})

    response = client.get(f"/prescriptions/{prescription.id}/audit", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["action"] == "submitted"
    assert data[0]["status"] == "pending_review"
    assert data[0]["performed_by"] == patient.id
    assert data[0]["notes"] is None
    assert data[0]["created_at"] is not None


def test_patient_cannot_view_another_patients_audit(client, db):
    owner = _patient(db, "audit-owner@example.com", "08000000102")
    other = _patient(db, "audit-other@example.com", "08000000103")
    pharmacy = _pharmacy(db, "Audit Pharmacy 2")
    prescription = _prescription(db, owner, pharmacy)
    token = create_access_token({"sub": other.email, "role": other.role})

    response = client.get(f"/prescriptions/{prescription.id}/audit", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403


def _verified_pharmacist(db, pharmacy, email, phone):
    pharmacist = User(full_name="Audit Pharmacist", email=email, phone_number=phone, hashed_password="hashed", role="pharmacist", pharmacy_id=pharmacy.id)
    db.add(pharmacist); db.flush()
    db.add(PharmacistProfile(
        user_id=pharmacist.id, pcn_number=f"PCN-{phone}", license_number=f"LIC-{phone}",
        license_expiry_date=__import__("datetime").date(2030, 1, 1), professional_document="doc.pdf",
        government_id_type="NIN", government_id_number=f"NIN-{phone}", government_id_document="nin.pdf",
        pharmacy_id=pharmacy.id, professional_position="Pharmacist", emergency_contact_name="Contact",
        emergency_contact_relationship="Sibling", emergency_contact_phone="08000000999", verification_status="verified"
    ))
    db.commit(); return pharmacist


def test_same_pharmacy_pharmacist_can_view_audit(client, db):
    patient = _patient(db, "audit-pharm-patient@example.com", "08000000104")
    pharmacy = _pharmacy(db, "Audit Pharmacy 3")
    prescription = _prescription(db, patient, pharmacy)
    pharmacist = _verified_pharmacist(db, pharmacy, "audit-pharmacist@example.com", "08000000105")
    token = create_access_token({"sub": pharmacist.email, "role": pharmacist.role})

    response = client.get(f"/prescriptions/{prescription.id}/audit", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert len(response.json()) == 1


def test_different_pharmacy_pharmacist_cannot_view_audit(client, db):
    patient = _patient(db, "audit-pharm-owner@example.com", "08000000106")
    pharmacy_a = _pharmacy(db, "Audit Pharmacy A")
    pharmacy_b = _pharmacy(db, "Audit Pharmacy B")
    prescription = _prescription(db, patient, pharmacy_a)
    pharmacist = _verified_pharmacist(db, pharmacy_b, "audit-pharmacist-b@example.com", "08000000107")
    token = create_access_token({"sub": pharmacist.email, "role": pharmacist.role})

    response = client.get(f"/prescriptions/{prescription.id}/audit", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403


def test_admin_can_view_prescription_audit(client, db):
    patient = _patient(db, "audit-admin-patient@example.com", "08000000108")
    pharmacy = _pharmacy(db, "Audit Pharmacy 4")
    prescription = _prescription(db, patient, pharmacy)
    admin = User(full_name="Audit Admin", email="audit-admin@example.com", phone_number="08000000109", hashed_password="hashed", role="admin")
    db.add(admin); db.commit()
    token = create_access_token({"sub": admin.email, "role": admin.role})

    response = client.get(f"/prescriptions/{prescription.id}/audit", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200


def test_courier_cannot_view_prescription_audit(client, db):
    patient = _patient(db, "audit-courier-patient@example.com", "08000000110")
    pharmacy = _pharmacy(db, "Audit Pharmacy 5")
    prescription = _prescription(db, patient, pharmacy)
    courier = User(full_name="Audit Courier", email="audit-courier@example.com", phone_number="08000000111", hashed_password="hashed", role="courier")
    db.add(courier); db.commit()
    token = create_access_token({"sub": courier.email, "role": courier.role})

    response = client.get(f"/prescriptions/{prescription.id}/audit", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403
