from datetime import datetime

from app.models import User, Order, Pharmacy, Prescription, PharmacistProfile
from app.security import create_access_token


def test_patient_can_submit_prescription_for_own_order(client, db):
    patient = User(
        full_name="Patient One",
        email="patient@example.com",
        phone_number="08000000001",
        hashed_password="hashed",
        role="patient",
    )

    pharmacy = Pharmacy(
        name="Aegis Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, pharmacy])
    db.commit()
    db.refresh(patient)
    db.refresh(pharmacy)

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Amoxicillin",
        quantity=1,
    )

    db.add(order)
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": patient.email,
        "role": patient.role,
    })

    response = client.post(
        "/prescriptions",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "order_id": order.id,
            "document_reference": "prescriptions/patient-one/amoxicillin.pdf",
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["patient_id"] == patient.id
    assert data["order_id"] == order.id
    assert data["document_reference"] == "prescriptions/patient-one/amoxicillin.pdf"
    assert data["status"] == "pending_review"
    assert data["reviewed_by"] is None
    assert data["reviewed_at"] is None
    assert data["review_notes"] is None


def test_prescription_submission_does_not_change_order_status(client, db):
    patient = User(
        full_name="Patient Two",
        email="patient2@example.com",
        phone_number="08000000002",
        hashed_password="hashed",
        role="patient",
    )

    pharmacy = Pharmacy(
        name="Aegis Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, pharmacy])
    db.commit()
    db.refresh(patient)
    db.refresh(pharmacy)

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Amoxicillin",
        quantity=1,
    )

    db.add(order)
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": patient.email,
        "role": patient.role,
    })

    response = client.post(
        "/prescriptions",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "order_id": order.id,
            "document_reference": "prescriptions/patient-two/amoxicillin.pdf",
        },
    )

    assert response.status_code == 201

    db.refresh(order)
    assert order.status == "pending"


def test_patient_cannot_submit_prescription_for_another_users_order(client, db):
    patient_one = User(
        full_name="Patient One",
        email="patient1@example.com",
        phone_number="08000000001",
        hashed_password="hashed",
        role="patient",
    )

    patient_two = User(
        full_name="Patient Two",
        email="patient2@example.com",
        phone_number="08000000002",
        hashed_password="hashed",
        role="patient",
    )

    pharmacy = Pharmacy(
        name="Aegis Pharmacy",
        city="Lagos",
    )

    db.add_all([patient_one, patient_two, pharmacy])
    db.commit()
    db.refresh(patient_one)
    db.refresh(patient_two)
    db.refresh(pharmacy)

    order = Order(
        patient_id=patient_two.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Amoxicillin",
        quantity=1,
    )

    db.add(order)
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": patient_one.email,
        "role": patient_one.role,
    })

    response = client.post(
        "/prescriptions",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "order_id": order.id,
            "document_reference": "prescriptions/unauthorized.pdf",
        },
    )

    assert response.status_code == 404


def test_patient_cannot_submit_prescription_for_nonexistent_order(client, db):
    patient = User(
        full_name="Patient",
        email="patient@example.com",
        phone_number="08000000001",
        hashed_password="hashed",
        role="patient",
    )

    db.add(patient)
    db.commit()
    db.refresh(patient)

    token = create_access_token({
        "sub": patient.email,
        "role": patient.role,
    })

    response = client.post(
        "/prescriptions",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "order_id": 999999,
            "document_reference": "prescriptions/missing-order.pdf",
        },
    )

    assert response.status_code == 404


def test_patient_cannot_submit_duplicate_prescription(client, db):
    patient = User(
        full_name="Patient",
        email="duplicate@example.com",
        phone_number="08000000003",
        hashed_password="hashed",
        role="patient",
    )

    pharmacy = Pharmacy(
        name="Aegis Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, pharmacy])
    db.commit()
    db.refresh(patient)
    db.refresh(pharmacy)

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Amoxicillin",
        quantity=1,
    )

    db.add(order)
    db.commit()
    db.refresh(order)

    prescription = Prescription(
        patient_id=patient.id,
        order_id=order.id,
        document_reference="prescriptions/existing.pdf",
    )

    db.add(prescription)
    db.commit()

    token = create_access_token({
        "sub": patient.email,
        "role": patient.role,
    })

    response = client.post(
        "/prescriptions",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "order_id": order.id,
            "document_reference": "prescriptions/duplicate.pdf",
        },
    )

    assert response.status_code == 409

    prescriptions = (
        db.query(Prescription)
        .filter(Prescription.order_id == order.id)
        .all()
    )

    assert len(prescriptions) == 1


def test_unauthenticated_user_cannot_submit_prescription(client, db):
    response = client.post(
        "/prescriptions",
        json={
            "order_id": 1,
            "document_reference": "prescriptions/unauthenticated.pdf",
        },
    )

    assert response.status_code == 401


def _create_review_fixture(db):
    patient = User(
        full_name="Patient Review",
        email="review-patient@example.com",
        phone_number="08000000010",
        hashed_password="hashed",
        role="patient",
    )

    pharmacist = User(
        full_name="Pharmacist Review",
        email="review-pharmacist@example.com",
        phone_number="08000000011",
        hashed_password="hashed",
        role="pharmacist",
        pharmacy_id=1,
    )

    pharmacy = Pharmacy(
        name="Review Pharmacy",
        city="Lagos",
    )

    db.add(pharmacy)
    db.flush()

    pharmacist.pharmacy_id = pharmacy.id
    db.add_all([patient, pharmacist])
    db.flush()

    profile = PharmacistProfile(
        user_id=pharmacist.id,
        pcn_number="PCN-REVIEW-001",
        license_number="LIC-REVIEW-001",
        license_expiry_date=datetime(2030, 1, 1).date(),
        professional_document="documents/pharmacist.pdf",
        government_id_type="NIN",
        government_id_number="NIN-REVIEW-001",
        government_id_document="documents/nin.pdf",
        pharmacy_id=pharmacy.id,
        professional_position="Pharmacist",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000012",
        verification_status="verified",
    )

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Amoxicillin",
        quantity=1,
    )

    db.add_all([profile, order])
    db.commit()
    db.refresh(patient)
    db.refresh(pharmacist)
    db.refresh(pharmacy)
    db.refresh(order)

    prescription = Prescription(
        patient_id=patient.id,
        order_id=order.id,
        document_reference="prescriptions/review.pdf",
    )

    db.add(prescription)
    db.commit()
    db.refresh(prescription)

    token = create_access_token({
        "sub": pharmacist.email,
        "role": pharmacist.role,
    })

    return patient, pharmacist, pharmacy, order, prescription, token


def test_verified_pharmacist_can_approve_prescription(client, db):
    _, pharmacist, _, order, prescription, token = _create_review_fixture(db)

    response = client.post(
        f"/prescriptions/{prescription.id}/review",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "status": "approved",
            "review_notes": "Prescription verified.",
        },
    )

    assert response.status_code == 200

    data = response.json()
    assert data["status"] == "approved"
    assert data["reviewed_by"] == pharmacist.id
    assert data["reviewed_at"] is not None
    assert data["review_notes"] == "Prescription verified."

    db.refresh(prescription)
    db.refresh(order)

    assert prescription.status == "approved"
    assert prescription.reviewed_by == pharmacist.id
    assert prescription.reviewed_at is not None
    assert order.status == "pending"


def test_verified_pharmacist_can_reject_prescription(client, db):
    _, pharmacist, _, order, prescription, token = _create_review_fixture(db)

    response = client.post(
        f"/prescriptions/{prescription.id}/review",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "status": "rejected",
            "review_notes": "Prescription could not be verified.",
        },
    )

    assert response.status_code == 200

    db.refresh(prescription)
    db.refresh(order)

    assert prescription.status == "rejected"
    assert prescription.reviewed_by == pharmacist.id
    assert prescription.reviewed_at is not None
    assert prescription.review_notes == "Prescription could not be verified."
    assert order.status == "pending"


def test_pharmacist_cannot_review_prescription_from_another_pharmacy(client, db):
    _, _, pharmacy_a, order, prescription, _ = _create_review_fixture(db)

    pharmacy_b = Pharmacy(
        name="Other Pharmacy",
        city="Abuja",
    )

    pharmacist_b = User(
        full_name="Other Pharmacist",
        email="other-pharmacist@example.com",
        phone_number="08000000013",
        hashed_password="hashed",
        role="pharmacist",
    )

    db.add_all([pharmacy_b, pharmacist_b])
    db.flush()
    pharmacist_b.pharmacy_id = pharmacy_b.id

    profile_b = PharmacistProfile(
        user_id=pharmacist_b.id,
        pcn_number="PCN-REVIEW-002",
        license_number="LIC-REVIEW-002",
        license_expiry_date=datetime(2030, 1, 1).date(),
        professional_document="documents/pharmacist-b.pdf",
        government_id_type="NIN",
        government_id_number="NIN-REVIEW-002",
        government_id_document="documents/nin-b.pdf",
        pharmacy_id=pharmacy_b.id,
        professional_position="Pharmacist",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000014",
        verification_status="verified",
    )

    db.add(profile_b)
    db.commit()

    token = create_access_token({
        "sub": pharmacist_b.email,
        "role": pharmacist_b.role,
    })

    response = client.post(
        f"/prescriptions/{prescription.id}/review",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "status": "approved",
            "review_notes": "Unauthorized pharmacy review.",
        },
    )

    assert response.status_code == 404
    assert pharmacy_a.id != pharmacy_b.id
    assert order.pharmacy_id == pharmacy_a.id


def test_patient_cannot_review_prescription(client, db):
    patient, _, _, _, prescription, _ = _create_review_fixture(db)

    token = create_access_token({
        "sub": patient.email,
        "role": patient.role,
    })

    response = client.post(
        f"/prescriptions/{prescription.id}/review",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "status": "approved",
            "review_notes": "Unauthorized review.",
        },
    )

    assert response.status_code == 403


def test_unverified_pharmacist_cannot_review_prescription(client, db):
    _, pharmacist, _, _, prescription, _ = _create_review_fixture(db)

    profile = db.query(PharmacistProfile).filter(
        PharmacistProfile.user_id == pharmacist.id
    ).first()
    profile.verification_status = "pending"
    db.commit()

    token = create_access_token({
        "sub": pharmacist.email,
        "role": pharmacist.role,
    })

    response = client.post(
        f"/prescriptions/{prescription.id}/review",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "status": "approved",
            "review_notes": "Unverified review.",
        },
    )

    assert response.status_code == 403


def test_invalid_prescription_review_status_is_rejected(client, db):
    _, _, _, _, prescription, token = _create_review_fixture(db)

    response = client.post(
        f"/prescriptions/{prescription.id}/review",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "status": "processing",
            "review_notes": "Invalid status.",
        },
    )

    assert response.status_code == 400


def test_reviewed_prescription_cannot_be_reviewed_again(client, db):
    _, _, _, _, prescription, token = _create_review_fixture(db)

    first_response = client.post(
        f"/prescriptions/{prescription.id}/review",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "status": "approved",
            "review_notes": "Approved.",
        },
    )

    assert first_response.status_code == 200

    second_response = client.post(
        f"/prescriptions/{prescription.id}/review",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "status": "rejected",
            "review_notes": "Attempted second review.",
        },
    )

    assert second_response.status_code == 409


def test_courier_cannot_review_prescription(client, db):
    _, _, _, _, prescription, _ = _create_review_fixture(db)

    courier = User(
        full_name="Courier",
        email="review-courier@example.com",
        phone_number="08000000015",
        hashed_password="hashed",
        role="courier",
    )
    db.add(courier)
    db.commit()

    token = create_access_token({
        "sub": courier.email,
        "role": courier.role,
    })

    response = client.post(
        f"/prescriptions/{prescription.id}/review",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "status": "approved",
            "review_notes": "Unauthorized courier review.",
        },
    )

    assert response.status_code == 403



def test_patient_can_fetch_prescription_for_own_order(client, db):
    patient, _, _, order, prescription, _ = _create_review_fixture(db)

    token = create_access_token({
        "sub": patient.email,
        "role": patient.role,
    })

    response = client.get(
        f"/prescriptions/order/{order.id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["id"] == prescription.id
    assert response.json()["order_id"] == order.id


def test_pharmacist_can_fetch_prescription_for_pharmacy_order(client, db):
    _, pharmacist, _, order, prescription, token = _create_review_fixture(db)

    response = client.get(
        f"/prescriptions/order/{order.id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["id"] == prescription.id
    assert response.json()["order_id"] == order.id
    assert pharmacist.pharmacy_id == order.pharmacy_id


def test_pharmacist_cannot_fetch_prescription_from_another_pharmacy(client, db):
    _, _, _, order, prescription, _ = _create_review_fixture(db)

    pharmacy_b = Pharmacy(name="Other Pharmacy", city="Abuja")
    pharmacist_b = User(
        full_name="Other Pharmacist",
        email="other-fetch-pharmacist@example.com",
        phone_number="08000000016",
        hashed_password="hashed",
        role="pharmacist",
    )
    db.add_all([pharmacy_b, pharmacist_b])
    db.flush()
    pharmacist_b.pharmacy_id = pharmacy_b.id

    profile_b = PharmacistProfile(
        user_id=pharmacist_b.id,
        pcn_number="PCN-FETCH-002",
        license_number="LIC-FETCH-002",
        license_expiry_date=datetime(2030, 1, 1).date(),
        professional_document="documents/pharmacist-b.pdf",
        government_id_type="NIN",
        government_id_number="NIN-FETCH-002",
        government_id_document="documents/nin-b.pdf",
        pharmacy_id=pharmacy_b.id,
        professional_position="Pharmacist",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000017",
        verification_status="verified",
    )
    db.add(profile_b)
    db.commit()

    token = create_access_token({
        "sub": pharmacist_b.email,
        "role": pharmacist_b.role,
    })

    response = client.get(
        f"/prescriptions/order/{order.id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403
    assert prescription.order_id == order.id
