from app.models import User, Order, Pharmacy, Prescription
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
