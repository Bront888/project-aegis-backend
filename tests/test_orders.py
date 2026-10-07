from app.crud import get_orders, get_order, update_order, delete_order
from app.models import User, Order, Pharmacy, PharmacistProfile, CourierProfile
from app.schemas import MedicineOrder
from app.security import create_access_token
from datetime import date

def test_admin_can_list_all_orders(db):
    patient = User(
        full_name="Patient One",
        email="patient@example.com",
        phone_number="08000000001",
        hashed_password="hashed",
        role="patient",
    )

    admin = User(
        full_name="Admin User",
        email="admin@example.com",
        phone_number="08000000002",
        hashed_password="hashed",
        role="admin",
    )

    db.add_all([patient, admin])
    db.commit()
    db.refresh(patient)
    db.refresh(admin)


    pharmacy = Pharmacy(
    name="Aegis Pharmacy",
    city="Lagos",
)

    db.add(pharmacy)
    db.commit()
    db.refresh(pharmacy)


    order_one = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=2,
    )

    order_two = Order(
        patient_id=admin.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Amoxicillin",
        quantity=1,
    )

    db.add_all([order_one, order_two])
    db.commit()

    orders = get_orders(db, admin)


    assert len(orders) == 2



def test_patient_can_only_list_own_orders(db):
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

    order_one = Order(
        patient_id=patient_one.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=2,
    )

    order_two = Order(
        patient_id=patient_two.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Amoxicillin",
        quantity=1,
    )

    db.add_all([order_one, order_two])
    db.commit()

    orders = get_orders(db, patient_one)

    assert len(orders) == 1
    assert orders[0].patient_id == patient_one.id
    assert orders[0].medicine_name == "Paracetamol"


def test_admin_can_view_another_users_order(db):
    patient = User(
        full_name="Patient",
        email="patient@example.com",
        phone_number="08000000001",
        hashed_password="hashed",
        role="patient",
    )

    admin = User(
        full_name="Admin",
        email="admin@example.com",
        phone_number="08000000002",
        hashed_password="hashed",
        role="admin",
    )

    pharmacy = Pharmacy(
        name="Aegis Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, admin, pharmacy])
    db.commit()

    db.refresh(patient)
    db.refresh(admin)
    db.refresh(pharmacy)

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=2,
    )

    db.add(order)
    db.commit()
    db.refresh(order)

    result = get_order(db, order.id, admin)

    assert result is not None
    assert result.id == order.id
    assert result.patient_id == patient.id



def test_admin_cannot_update_another_users_order(db):
    patient = User(
        full_name="Patient",
        email="patient@example.com",
        phone_number="08000000001",
        hashed_password="hashed",
        role="patient",
    )

    admin = User(
        full_name="Admin",
        email="admin@example.com",
        phone_number="08000000002",
        hashed_password="hashed",
        role="admin",
    )

    pharmacy = Pharmacy(
        name="Aegis Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, admin, pharmacy])
    db.commit()

    db.refresh(patient)
    db.refresh(admin)
    db.refresh(pharmacy)

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=2,
    )

    db.add(order)
    db.commit()
    db.refresh(order)

    update_data = MedicineOrder(
        medicine_name="Amoxicillin",
        quantity=5,
        pharmacy_id=pharmacy.id,
    )

    result = update_order(
        db,
        order.id,
        update_data,
        admin,
    )

    assert result is None

    db.refresh(order)

    assert order.medicine_name == "Paracetamol"
    assert order.quantity == 2


def test_admin_cannot_delete_another_users_order(db):
    patient = User(
        full_name="Patient",
        email="patient@example.com",
        phone_number="08000000001",
        hashed_password="hashed",
        role="patient",
    )

    admin = User(
        full_name="Admin",
        email="admin@example.com",
        phone_number="08000000002",
        hashed_password="hashed",
        role="admin",
    )

    pharmacy = Pharmacy(
        name="Aegis Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, admin, pharmacy])
    db.commit()

    db.refresh(patient)
    db.refresh(admin)
    db.refresh(pharmacy)

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=2,
    )

    db.add(order)
    db.commit()
    db.refresh(order)

    result = delete_order(
        db,
        order.id,
        admin,
    )

    assert result is None

    remaining_order = db.query(Order).filter(Order.id == order.id).first()

    assert remaining_order is not None



def test_create_pharmacy_requires_authentication(client):
    response = client.post(
        "/pharmacies",
        json={
            "name": "Test Pharmacy",
            "city": "Lagos",
        },
    )

    assert response.status_code == 401


def test_patient_cannot_create_pharmacy(client, db):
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
        "role": patient.role,})

    response = client.post(
        "/pharmacies",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "Test Pharmacy",
            "city": "Lagos",
        },
    )

    assert response.status_code == 403



def test_admin_can_create_pharmacy(client, db):
    admin = User(
        full_name="Admin",
        email="admin@example.com",
        phone_number="08000000002",
        hashed_password="hashed",
        role="admin",
    )

    db.add(admin)
    db.commit()
    db.refresh(admin)

    token = create_access_token({"sub": admin.email,
                                 "role": admin.role
                                 })

    response = client.post(
        "/pharmacies",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "Admin Pharmacy",
            "city": "Lagos",
        },
    )

    assert response.status_code == 201
    assert response.json()["name"] == "Admin Pharmacy"


def test_patient_can_list_own_orders_through_api(client, db):
    patient = User(
        full_name="Patient",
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
        medicine_name="Paracetamol",
        quantity=2,
    )

    db.add(order)
    db.commit()

    token = create_access_token({
        "sub": patient.email,
        "role": patient.role
    })

    response = client.get(
        "/orders",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["medicine_name"] == "Paracetamol"


def test_patient_cannot_view_another_users_order_through_api(client, db):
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
        "role": patient_one.role
    })

    response = client.get(
        f"/orders/{order.id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 404


def test_admin_can_list_all_orders_through_api(client, db):
    patient = User(
        full_name="Patient",
        email="patient@example.com",
        phone_number="08000000001",
        hashed_password="hashed",
        role="patient",
    )

    admin = User(
        full_name="Admin",
        email="admin@example.com",
        phone_number="08000000002",
        hashed_password="hashed",
        role="admin",
    )

    pharmacy = Pharmacy(
        name="Aegis Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, admin, pharmacy])
    db.commit()

    db.refresh(patient)
    db.refresh(admin)
    db.refresh(pharmacy)

    order_one = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=2,
    )

    order_two = Order(
        patient_id=admin.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Amoxicillin",
        quantity=1,
    )

    db.add_all([order_one, order_two])
    db.commit()

    token = create_access_token({"sub": admin.email, "role": admin.role})

    response = client.get(
        "/orders",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200

    orders = response.json()

    assert len(orders) == 2
    assert {order["medicine_name"] for order in orders} == {
        "Paracetamol",
        "Amoxicillin",
    }


def test_admin_cannot_update_another_users_order_through_api(client, db):
    patient = User(
        full_name="Patient",
        email="patient@example.com",
        phone_number="08000000001",
        hashed_password="hashed",
        role="patient",
    )

    admin = User(
        full_name="Admin",
        email="admin@example.com",
        phone_number="08000000002",
        hashed_password="hashed",
        role="admin",
    )

    pharmacy = Pharmacy(
        name="Aegis Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, admin, pharmacy])
    db.commit()

    db.refresh(patient)
    db.refresh(admin)
    db.refresh(pharmacy)

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=2,
    )

    db.add(order)
    db.commit()
    db.refresh(order)

    token = create_access_token({"sub": admin.email, "role": admin.role})

    response = client.put(
        f"/orders/{order.id}",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "medicine_name": "Amoxicillin",
            "quantity": 5,
            "pharmacy_id": pharmacy.id,
        },
    )

    assert response.status_code == 404

    db.refresh(order)

    assert order.medicine_name == "Paracetamol"
    assert order.quantity == 2


def test_admin_cannot_delete_another_users_order_through_api(client, db):
    patient = User(
        full_name="Patient",
        email="patient@example.com",
        phone_number="08000000001",
        hashed_password="hashed",
        role="patient",
    )

    admin = User(
        full_name="Admin",
        email="admin@example.com",
        phone_number="08000000002",
        hashed_password="hashed",
        role="admin",
    )

    pharmacy = Pharmacy(
        name="Aegis Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, admin, pharmacy])
    db.commit()

    db.refresh(patient)
    db.refresh(admin)
    db.refresh(pharmacy)

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=2,
    )

    db.add(order)
    db.commit()
    db.refresh(order)

    token = create_access_token({"sub": admin.email, "role": admin.role})

    response = client.delete(
        f"/orders/{order.id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 404

    remaining_order = (
        db.query(Order)
        .filter(Order.id == order.id)
        .first()
    )

    assert remaining_order is not None



def test_patient_can_transition_own_order_to_processing(client, db):
    patient = User(
        full_name="Patient",
        email="transition@example.com",
        phone_number="08000000003",
        hashed_password="hashed",
        role="patient",
    )

    pharmacy = Pharmacy(
        name="Transition Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, pharmacy])
    db.commit()
    db.refresh(patient)
    db.refresh(pharmacy)

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=2,
    )

    db.add(order)
    db.commit()
    db.refresh(order)

    token = create_access_token({"sub": patient.email, "role": patient.role})

    response = client.post(
        f"/orders/{order.id}/transition",
        headers={"Authorization": f"Bearer {token}"},
        json={"status": "processing"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "processing"


def test_invalid_order_transition_returns_400(client, db):
    patient = User(
        full_name="Patient",
        email="invalid-transition@example.com",
        phone_number="08000000004",
        hashed_password="hashed",
        role="patient",
    )

    pharmacy = Pharmacy(
        name="Transition Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, pharmacy])
    db.commit()
    db.refresh(patient)
    db.refresh(pharmacy)

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=2,
    )

    db.add(order)
    db.commit()
    db.refresh(order)

    token = create_access_token({"sub": patient.email, "role": patient.role})

    response = client.post(
        f"/orders/{order.id}/transition",
        headers={"Authorization": f"Bearer {token}"},
        json={"status": "delivered"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid order status transition"


def test_processing_order_cannot_be_updated(client, db):
    patient = User(
        full_name="Patient",
        email="locked@example.com",
        phone_number="08000000005",
        hashed_password="hashed",
        role="patient",
    )

    pharmacy = Pharmacy(
        name="Locked Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, pharmacy])
    db.commit()
    db.refresh(patient)
    db.refresh(pharmacy)

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=2,
        status="processing",
    )

    db.add(order)
    db.commit()
    db.refresh(order)

    token = create_access_token({"sub": patient.email, "role": patient.role})

    response = client.put(
        f"/orders/{order.id}",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "medicine_name": "Amoxicillin",
            "quantity": 5,
            "pharmacy_id": pharmacy.id,
        },
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Order cannot be updated after processing has started"
    )

    db.refresh(order)

    assert order.medicine_name == "Paracetamol"
    assert order.quantity == 2


def test_transition_requires_authentication(client, db):
    response = client.post(
        "/orders/999/transition",
        json={"status": "processing"},
    )

    assert response.status_code == 401


def test_patient_cannot_transition_another_users_order(client, db):
    patient_one = User(
        full_name="Patient One",
        email="transition-owner@example.com",
        phone_number="08000000006",
        hashed_password="hashed",
        role="patient",
    )

    patient_two = User(
        full_name="Patient Two",
        email="transition-other@example.com",
        phone_number="08000000007",
        hashed_password="hashed",
        role="patient",
    )

    pharmacy = Pharmacy(
        name="Ownership Pharmacy",
        city="Lagos",
    )

    db.add_all([patient_one, patient_two, pharmacy])
    db.commit()
    db.refresh(patient_one)
    db.refresh(patient_two)
    db.refresh(pharmacy)

    order = Order(
        patient_id=patient_one.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=2,
    )

    db.add(order)
    db.commit()
    db.refresh(order)

    token = create_access_token({"sub": patient_two.email, "role": patient_two.role})

    response = client.post(
        f"/orders/{order.id}/transition",
        headers={"Authorization": f"Bearer {token}"},
        json={"status": "processing"},
    )

    assert response.status_code == 404



def test_patient_cannot_change_order_pharmacy(client, db):
    patient = User(
        full_name="Patient",
        email="pharmacy-lock@example.com",
        phone_number="08000000008",
        hashed_password="hashed",
        role="patient",
    )

    pharmacy_one = Pharmacy(
        name="Original Pharmacy",
        city="Lagos",
    )

    pharmacy_two = Pharmacy(
        name="New Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, pharmacy_one, pharmacy_two])
    db.commit()
    db.refresh(patient)
    db.refresh(pharmacy_one)
    db.refresh(pharmacy_two)

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy_one.id,
        medicine_name="Paracetamol",
        quantity=2,
    )

    db.add(order)
    db.commit()
    db.refresh(order)

    token = create_access_token({"sub": patient.email, "role": patient.role})

    response = client.put(
        f"/orders/{order.id}",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "medicine_name": "Amoxicillin",
            "quantity": 5,
            "pharmacy_id": pharmacy_two.id,
        },
    )

    assert response.status_code == 200

    db.refresh(order)

    assert order.pharmacy_id == pharmacy_one.id
    assert order.medicine_name == "Amoxicillin"
    assert order.quantity == 5


def test_patient_cannot_review_order(client, db):
    patient = User(
        full_name="Review Patient",
        email="review.patient@example.com",
        phone_number="08000000025",
        hashed_password="hashed",
        role="patient",
    )

    pharmacy = Pharmacy(
        name="Review Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, pharmacy])
    db.commit()
    db.refresh(patient)
    db.refresh(pharmacy)

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=2,
    )

    db.add(order)
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": patient.email,
        "role": patient.role,
    })

    response = client.post(
        f"/orders/{order.id}/review",
        json={"status": "processing"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403


def test_courier_cannot_review_order(client, db):
    courier = User(
        full_name="Review Courier",
        email="review.courier@example.com",
        phone_number="08000000026",
        hashed_password="hashed",
        role="courier",
    )

    pharmacy = Pharmacy(
        name="Courier Review Pharmacy",
        city="Lagos",
    )

    db.add_all([courier, pharmacy])
    db.commit()
    db.refresh(courier)
    db.refresh(pharmacy)

    order = Order(
        patient_id=courier.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Amoxicillin",
        quantity=1,
    )

    db.add(order)
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": courier.email,
        "role": courier.role,
    })

    response = client.post(
        f"/orders/{order.id}/review",
        json={"status": "processing"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403


def test_pharmacist_can_review_order_from_own_pharmacy(client, db):
    patient = User(
        full_name="Review Patient",
        email="review.success.patient@example.com",
        phone_number="08000000027",
        hashed_password="hashed",
        role="patient",
    )

    pharmacist = User(
        full_name="Review Pharmacist",
        email="review.success.pharmacist@example.com",
        phone_number="08000000028",
        hashed_password="hashed",
        role="pharmacist",
    )

    pharmacy = Pharmacy(
        name="Aegis Review Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, pharmacist, pharmacy])
    db.commit()
    db.refresh(patient)
    db.refresh(pharmacist)
    db.refresh(pharmacy)

    pharmacist.pharmacy_id = pharmacy.id

    profile = PharmacistProfile(
        user_id=pharmacist.id,
        pcn_number="PCN-REVIEW-001",
        license_number="LIC-REVIEW-001",
        license_expiry_date=date(2028, 12, 31),
        professional_document="professional.pdf",
        government_id_type="NIN",
        government_id_number="12345678923",
        government_id_document="nin.pdf",
        pharmacy_id=pharmacy.id,
        professional_position="Pharmacist",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000028",
        verification_status="verified",
    )

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=2,
        status="pending",
    )

    db.add_all([profile, order])
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": pharmacist.email,
        "role": pharmacist.role,
    })

    response = client.post(
        f"/orders/{order.id}/review",
        json={"status": "processing"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["id"] == order.id
    assert response.json()["status"] == "processing"


def test_pharmacist_cannot_review_order_from_another_pharmacy(client, db):
    patient = User(
        full_name="Isolation Patient",
        email="isolation.patient@example.com",
        phone_number="08000000029",
        hashed_password="hashed",
        role="patient",
    )

    pharmacist = User(
        full_name="Isolation Pharmacist",
        email="isolation.pharmacist@example.com",
        phone_number="08000000030",
        hashed_password="hashed",
        role="pharmacist",
    )

    pharmacy_a = Pharmacy(
        name="Pharmacy A",
        city="Lagos",
    )

    pharmacy_b = Pharmacy(
        name="Pharmacy B",
        city="Lagos",
    )

    db.add_all([
        patient,
        pharmacist,
        pharmacy_a,
        pharmacy_b,
    ])
    db.commit()

    db.refresh(patient)
    db.refresh(pharmacist)
    db.refresh(pharmacy_a)
    db.refresh(pharmacy_b)

    pharmacist.pharmacy_id = pharmacy_a.id

    profile = PharmacistProfile(
        user_id=pharmacist.id,
        pcn_number="PCN-ISOLATION-001",
        license_number="LIC-ISOLATION-001",
        license_expiry_date=date(2028, 12, 31),
        professional_document="professional.pdf",
        government_id_type="NIN",
        government_id_number="12345678924",
        government_id_document="nin.pdf",
        pharmacy_id=pharmacy_a.id,
        professional_position="Pharmacist",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000030",
        verification_status="verified",
    )

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy_b.id,
        medicine_name="Amoxicillin",
        quantity=1,
        status="pending",
    )

    db.add_all([profile, order])
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": pharmacist.email,
        "role": pharmacist.role,
    })

    response = client.post(
        f"/orders/{order.id}/review",
        json={"status": "processing"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 404

    db.refresh(order)
    assert order.status == "pending"

def test_pharmacist_can_reject_order_from_own_pharmacy(client, db):
    patient = User(
        full_name="Reject Patient",
        email="reject.patient@example.com",
        phone_number="08000000031",
        hashed_password="hashed",
        role="patient",
    )

    pharmacist = User(
        full_name="Reject Pharmacist",
        email="reject.pharmacist@example.com",
        phone_number="08000000032",
        hashed_password="hashed",
        role="pharmacist",
    )

    pharmacy = Pharmacy(
        name="Aegis Rejection Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, pharmacist, pharmacy])
    db.commit()

    db.refresh(patient)
    db.refresh(pharmacist)
    db.refresh(pharmacy)

    pharmacist.pharmacy_id = pharmacy.id

    profile = PharmacistProfile(
        user_id=pharmacist.id,
        pcn_number="PCN-REJECT-001",
        license_number="LIC-REJECT-001",
        license_expiry_date=date(2028, 12, 31),
        professional_document="professional.pdf",
        government_id_type="NIN",
        government_id_number="12345678925",
        government_id_document="nin.pdf",
        pharmacy_id=pharmacy.id,
        professional_position="Pharmacist",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000032",
        verification_status="verified",
    )

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Amoxicillin",
        quantity=1,
        status="pending",
    )

    db.add_all([profile, order])
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": pharmacist.email,
        "role": pharmacist.role,
    })

    response = client.post(
        f"/orders/{order.id}/review",
        json={"status": "rejected"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["id"] == order.id
    assert response.json()["status"] == "rejected"

    db.refresh(order)
    assert order.status == "rejected"


def test_pharmacist_cannot_review_already_processed_order(client, db):
    patient = User(
        full_name="Locked Order Patient",
        email="locked.patient@example.com",
        phone_number="08000000033",
        hashed_password="hashed",
        role="patient",
    )

    pharmacist = User(
        full_name="Locked Order Pharmacist",
        email="locked.pharmacist@example.com",
        phone_number="08000000034",
        hashed_password="hashed",
        role="pharmacist",
    )

    pharmacy = Pharmacy(
        name="Locked Order Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, pharmacist, pharmacy])
    db.commit()

    db.refresh(patient)
    db.refresh(pharmacist)
    db.refresh(pharmacy)

    pharmacist.pharmacy_id = pharmacy.id

    profile = PharmacistProfile(
        user_id=pharmacist.id,
        pcn_number="PCN-LOCKED-001",
        license_number="LIC-LOCKED-001",
        license_expiry_date=date(2028, 12, 31),
        professional_document="professional.pdf",
        government_id_type="NIN",
        government_id_number="12345678926",
        government_id_document="nin.pdf",
        pharmacy_id=pharmacy.id,
        professional_position="Pharmacist",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000034",
        verification_status="verified",
    )

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=2,
        status="processing",
    )

    db.add_all([profile, order])
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": pharmacist.email,
        "role": pharmacist.role,
    })

    response = client.post(
        f"/orders/{order.id}/review",
        json={"status": "rejected"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Order has already been reviewed"

    db.refresh(order)
    assert order.status == "processing"


def test_verified_assigned_courier_can_start_delivery(client, db):
    patient = User(
        full_name="Delivery Patient",
        email="delivery.patient@example.com",
        phone_number="08000000035",
        hashed_password="hashed",
        role="patient",
    )

    courier = User(
        full_name="Delivery Courier",
        email="delivery.courier@example.com",
        phone_number="08000000036",
        hashed_password="hashed",
        role="courier",
    )

    pharmacy = Pharmacy(
        name="Delivery Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, courier, pharmacy])
    db.commit()

    db.refresh(patient)
    db.refresh(courier)
    db.refresh(pharmacy)

    profile = CourierProfile(
        user_id=courier.id,
        government_id_type="NIN",
        government_id_number="12345678927",
        government_id_document="nin.pdf",
        profile_document="profile.pdf",
        vehicle_type="Motorcycle",
        vehicle_registration_number="DEL-001-XY",
        driver_license_number="DL-DELIVERY-001",
        driver_license_expiry_date=date(2028, 12, 31),
        driver_license_document="license.pdf",
        delivery_coverage_area="Lagos Mainland",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000036",
        verification_status="verified",
    )

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=courier.id,
        medicine_name="Paracetamol",
        quantity=2,
        status="ready_for_delivery",
    )

    db.add_all([profile, order])
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": courier.email,
        "role": courier.role,
    })

    response = client.post(
        f"/orders/{order.id}/start-delivery",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "out_for_delivery"

    db.refresh(order)
    assert order.status == "out_for_delivery"


def test_wrong_courier_cannot_start_delivery(client, db):
    patient = User(
        full_name="Wrong Courier Patient",
        email="wrong.courier.patient@example.com",
        phone_number="08000000037",
        hashed_password="hashed",
        role="patient",
    )

    courier_one = User(
        full_name="Courier One",
        email="courier.one@example.com",
        phone_number="08000000038",
        hashed_password="hashed",
        role="courier",
    )

    courier_two = User(
        full_name="Courier Two",
        email="courier.two@example.com",
        phone_number="08000000039",
        hashed_password="hashed",
        role="courier",
    )

    pharmacy = Pharmacy(
        name="Wrong Courier Pharmacy",
        city="Lagos",
    )

    db.add_all([
        patient,
        courier_one,
        courier_two,
        pharmacy,
    ])
    db.commit()

    db.refresh(patient)
    db.refresh(courier_one)
    db.refresh(courier_two)
    db.refresh(pharmacy)

    profile = CourierProfile(
        user_id=courier_two.id,
        government_id_type="NIN",
        government_id_number="12345678928",
        government_id_document="nin.pdf",
        profile_document="profile.pdf",
        vehicle_type="Motorcycle",
        vehicle_registration_number="DEL-002-XY",
        driver_license_number="DL-DELIVERY-002",
        driver_license_expiry_date=date(2028, 12, 31),
        driver_license_document="license.pdf",
        delivery_coverage_area="Lagos Mainland",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000039",
        verification_status="verified",
    )

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=courier_one.id,
        medicine_name="Amoxicillin",
        quantity=1,
        status="ready_for_delivery",
    )

    db.add_all([profile, order])
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": courier_two.email,
        "role": courier_two.role,
    })

    response = client.post(
        f"/orders/{order.id}/start-delivery",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 404

    db.refresh(order)
    assert order.status == "ready_for_delivery"


def test_courier_cannot_start_delivery_from_processing(client, db):
    patient = User(
        full_name="Processing Patient",
        email="processing.patient@example.com",
        phone_number="08000000040",
        hashed_password="hashed",
        role="patient",
    )

    courier = User(
        full_name="Processing Courier",
        email="processing.courier@example.com",
        phone_number="08000000041",
        hashed_password="hashed",
        role="courier",
    )

    pharmacy = Pharmacy(
        name="Processing Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, courier, pharmacy])
    db.commit()

    db.refresh(patient)
    db.refresh(courier)
    db.refresh(pharmacy)

    profile = CourierProfile(
        user_id=courier.id,
        government_id_type="NIN",
        government_id_number="12345678929",
        government_id_document="nin.pdf",
        profile_document="profile.pdf",
        vehicle_type="Motorcycle",
        vehicle_registration_number="DEL-003-XY",
        driver_license_number="DL-DELIVERY-003",
        driver_license_expiry_date=date(2028, 12, 31),
        driver_license_document="license.pdf",
        delivery_coverage_area="Lagos Mainland",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000041",
        verification_status="verified",
    )

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=courier.id,
        medicine_name="Ibuprofen",
        quantity=1,
        status="processing",
    )

    db.add_all([profile, order])
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": courier.email,
        "role": courier.role,
    })

    response = client.post(
        f"/orders/{order.id}/start-delivery",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Order is not ready for delivery"

    db.refresh(order)
    assert order.status == "processing"


def test_patient_cannot_start_delivery(client, db):
    patient = User(
        full_name="Unauthorized Patient",
        email="unauthorized.patient@example.com",
        phone_number="08000000042",
        hashed_password="hashed",
        role="patient",
    )

    pharmacy = Pharmacy(
        name="Unauthorized Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, pharmacy])
    db.commit()
    db.refresh(patient)
    db.refresh(pharmacy)

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=1,
        status="ready_for_delivery",
    )

    db.add(order)
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": patient.email,
        "role": patient.role,
    })

    response = client.post(
        f"/orders/{order.id}/start-delivery",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403

    db.refresh(order)
    assert order.status == "ready_for_delivery"


def test_pharmacist_cannot_start_delivery(client, db):
    pharmacist = User(
        full_name="Unauthorized Pharmacist",
        email="unauthorized.pharmacist@example.com",
        phone_number="08000000043",
        hashed_password="hashed",
        role="pharmacist",
    )

    pharmacy = Pharmacy(
        name="Unauthorized Pharmacist Pharmacy",
        city="Lagos",
    )

    db.add_all([pharmacist, pharmacy])
    db.commit()
    db.refresh(pharmacist)
    db.refresh(pharmacy)

    pharmacist.pharmacy_id = pharmacy.id

    order = Order(
        patient_id=pharmacist.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Amoxicillin",
        quantity=1,
        status="ready_for_delivery",
    )

    db.add(order)
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": pharmacist.email,
        "role": pharmacist.role,
    })

    response = client.post(
        f"/orders/{order.id}/start-delivery",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403

    db.refresh(order)
    assert order.status == "ready_for_delivery"


def test_unverified_courier_cannot_start_delivery(client, db):
    patient = User(
        full_name="Unverified Courier Patient",
        email="unverified.patient@example.com",
        phone_number="08000000044",
        hashed_password="hashed",
        role="patient",
    )

    courier = User(
        full_name="Unverified Courier",
        email="unverified.courier@example.com",
        phone_number="08000000045",
        hashed_password="hashed",
        role="courier",
    )

    pharmacy = Pharmacy(
        name="Unverified Courier Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, courier, pharmacy])
    db.commit()

    db.refresh(patient)
    db.refresh(courier)
    db.refresh(pharmacy)

    profile = CourierProfile(
        user_id=courier.id,
        government_id_type="NIN",
        government_id_number="12345678930",
        government_id_document="nin.pdf",
        profile_document="profile.pdf",
        vehicle_type="Motorcycle",
        vehicle_registration_number="UNV-001-XY",
        driver_license_number="DL-UNVERIFIED-001",
        driver_license_expiry_date=date(2028, 12, 31),
        driver_license_document="license.pdf",
        delivery_coverage_area="Lagos Mainland",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000045",
        verification_status="pending",
    )

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=courier.id,
        medicine_name="Ibuprofen",
        quantity=1,
        status="ready_for_delivery",
    )

    db.add_all([profile, order])
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": courier.email,
        "role": courier.role,
    })

    response = client.post(
        f"/orders/{order.id}/start-delivery",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Courier account is not verified"

    db.refresh(order)
    assert order.status == "ready_for_delivery"


def test_verified_assigned_courier_can_complete_delivery(client, db):
    patient = User(
        full_name="Complete Delivery Patient",
        email="complete.delivery.patient@example.com",
        phone_number="08000000046",
        hashed_password="hashed",
        role="patient",
    )

    courier = User(
        full_name="Complete Delivery Courier",
        email="complete.delivery.courier@example.com",
        phone_number="08000000047",
        hashed_password="hashed",
        role="courier",
    )

    pharmacy = Pharmacy(
        name="Complete Delivery Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, courier, pharmacy])
    db.commit()

    db.refresh(patient)
    db.refresh(courier)
    db.refresh(pharmacy)

    profile = CourierProfile(
        user_id=courier.id,
        government_id_type="NIN",
        government_id_number="12345678931",
        government_id_document="nin.pdf",
        profile_document="profile.pdf",
        vehicle_type="Motorcycle",
        vehicle_registration_number="DEL-004-XY",
        driver_license_number="DL-DELIVERY-004",
        driver_license_expiry_date=date(2028, 12, 31),
        driver_license_document="license.pdf",
        delivery_coverage_area="Lagos Mainland",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000047",
        verification_status="verified",
    )

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=courier.id,
        medicine_name="Paracetamol",
        quantity=2,
        status="out_for_delivery",
    )

    db.add_all([profile, order])
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": courier.email,
        "role": courier.role,
    })

    response = client.post(
        f"/orders/{order.id}/complete-delivery",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["id"] == order.id
    assert response.json()["status"] == "delivered"

    db.refresh(order)
    assert order.status == "delivered"


def test_wrong_courier_cannot_complete_delivery(client, db):
    patient = User(
        full_name="Wrong Completion Patient",
        email="wrong.completion.patient@example.com",
        phone_number="08000000048",
        hashed_password="hashed",
        role="patient",
    )

    assigned_courier = User(
        full_name="Assigned Courier",
        email="assigned.completion.courier@example.com",
        phone_number="08000000049",
        hashed_password="hashed",
        role="courier",
    )

    wrong_courier = User(
        full_name="Wrong Courier",
        email="wrong.completion.courier@example.com",
        phone_number="08000000050",
        hashed_password="hashed",
        role="courier",
    )

    pharmacy = Pharmacy(
        name="Completion Security Pharmacy",
        city="Lagos",
    )

    db.add_all([
        patient,
        assigned_courier,
        wrong_courier,
        pharmacy,
    ])
    db.commit()

    db.refresh(patient)
    db.refresh(assigned_courier)
    db.refresh(wrong_courier)
    db.refresh(pharmacy)

    profile = CourierProfile(
        user_id=wrong_courier.id,
        government_id_type="NIN",
        government_id_number="12345678932",
        government_id_document="nin.pdf",
        profile_document="profile.pdf",
        vehicle_type="Motorcycle",
        vehicle_registration_number="DEL-005-XY",
        driver_license_number="DL-DELIVERY-005",
        driver_license_expiry_date=date(2028, 12, 31),
        driver_license_document="license.pdf",
        delivery_coverage_area="Lagos Mainland",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000050",
        verification_status="verified",
    )

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=assigned_courier.id,
        medicine_name="Amoxicillin",
        quantity=1,
        status="out_for_delivery",
    )

    db.add_all([profile, order])
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": wrong_courier.email,
        "role": wrong_courier.role,
    })

    response = client.post(
        f"/orders/{order.id}/complete-delivery",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 404

    db.refresh(order)
    assert order.status == "out_for_delivery"


def test_courier_cannot_complete_delivery_before_starting(client, db):
    patient = User(
        full_name="Early Completion Patient",
        email="early.completion.patient@example.com",
        phone_number="08000000051",
        hashed_password="hashed",
        role="patient",
    )

    courier = User(
        full_name="Early Completion Courier",
        email="early.completion.courier@example.com",
        phone_number="08000000052",
        hashed_password="hashed",
        role="courier",
    )

    pharmacy = Pharmacy(
        name="Early Completion Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, courier, pharmacy])
    db.commit()

    db.refresh(patient)
    db.refresh(courier)
    db.refresh(pharmacy)

    profile = CourierProfile(
        user_id=courier.id,
        government_id_type="NIN",
        government_id_number="12345678933",
        government_id_document="nin.pdf",
        profile_document="profile.pdf",
        vehicle_type="Motorcycle",
        vehicle_registration_number="DEL-006-XY",
        driver_license_number="DL-DELIVERY-006",
        driver_license_expiry_date=date(2028, 12, 31),
        driver_license_document="license.pdf",
        delivery_coverage_area="Lagos Mainland",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000052",
        verification_status="verified",
    )

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=courier.id,
        medicine_name="Ibuprofen",
        quantity=1,
        status="ready_for_delivery",
    )

    db.add_all([profile, order])
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": courier.email,
        "role": courier.role,
    })

    response = client.post(
        f"/orders/{order.id}/complete-delivery",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Order is not out for delivery"

    db.refresh(order)
    assert order.status == "ready_for_delivery"


def test_delivered_order_cannot_be_completed_again(client, db):
    patient = User(
        full_name="Terminal Patient",
        email="terminal.patient@example.com",
        phone_number="08000000053",
        hashed_password="hashed",
        role="patient",
    )

    courier = User(
        full_name="Terminal Courier",
        email="terminal.courier@example.com",
        phone_number="08000000054",
        hashed_password="hashed",
        role="courier",
    )

    pharmacy = Pharmacy(
        name="Terminal Pharmacy",
        city="Lagos",
    )

    db.add_all([patient, courier, pharmacy])
    db.commit()

    db.refresh(patient)
    db.refresh(courier)
    db.refresh(pharmacy)

    profile = CourierProfile(
        user_id=courier.id,
        government_id_type="NIN",
        government_id_number="12345678934",
        government_id_document="nin.pdf",
        profile_document="profile.pdf",
        vehicle_type="Motorcycle",
        vehicle_registration_number="DEL-007-XY",
        driver_license_number="DL-DELIVERY-007",
        driver_license_expiry_date=date(2028, 12, 31),
        driver_license_document="license.pdf",
        delivery_coverage_area="Lagos Mainland",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000054",
        verification_status="verified",
    )

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=courier.id,
        medicine_name="Paracetamol",
        quantity=1,
        status="delivered",
    )

    db.add_all([profile, order])
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": courier.email,
        "role": courier.role,
    })

    response = client.post(
        f"/orders/{order.id}/complete-delivery",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Order is not out for delivery"

    db.refresh(order)
    assert order.status == "delivered"


def test_admin_order_detail_returns_operational_context(client, db):
    patient = User(
        full_name="Detail Patient",
        email="detail.patient@example.com",
        phone_number="08000000101",
        hashed_password="hashed",
        role="patient",
    )
    courier = User(
        full_name="Detail Courier",
        email="detail.courier@example.com",
        phone_number="08000000102",
        hashed_password="hashed",
        role="courier",
    )
    admin = User(
        full_name="Detail Admin",
        email="detail.admin@example.com",
        phone_number="08000000103",
        hashed_password="hashed",
        role="admin",
    )
    pharmacy = Pharmacy(name="Detail Pharmacy", city="Lagos")
    db.add_all([patient, courier, admin, pharmacy])
    db.commit()
    db.refresh(patient)
    db.refresh(courier)
    db.refresh(admin)
    db.refresh(pharmacy)

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=courier.id,
        medicine_name="Amoxicillin",
        quantity=2,
        status="out_for_delivery",
        prescription_required=True,
    )
    db.add(order)
    db.commit()
    db.refresh(order)

    token = create_access_token({"sub": admin.email, "role": admin.role})
    response = client.get(
        f"/admin/orders/{order.id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": order.id,
        "patient_id": patient.id,
        "patient_name": "Detail Patient",
        "pharmacy_id": pharmacy.id,
        "pharmacy_name": "Detail Pharmacy",
        "courier_id": courier.id,
        "courier_name": "Detail Courier",
        "medicine_name": "Amoxicillin",
        "quantity": 2,
        "status": "out_for_delivery",
        "prescription_required": True,
        "payment_id": None,
        "payment_amount_kobo": None,
        "payment_currency": None,
        "payment_status": None,
        "payment_provider": None,
        "payment_provider_reference": None,
    }


def test_non_admin_cannot_access_admin_order_detail(client, db):
    patient = User(
        full_name="Non Admin Patient",
        email="non.admin.patient@example.com",
        phone_number="08000000104",
        hashed_password="hashed",
        role="patient",
    )
    pharmacy = Pharmacy(name="Protected Pharmacy", city="Lagos")
    db.add_all([patient, pharmacy])
    db.commit()
    db.refresh(patient)
    db.refresh(pharmacy)

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=1,
    )
    db.add(order)
    db.commit()
    db.refresh(order)

    token = create_access_token({"sub": patient.email, "role": patient.role})
    response = client.get(
        f"/admin/orders/{order.id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403


def test_admin_order_detail_returns_404_for_unknown_order(client, db):
    admin = User(
        full_name="Missing Order Admin",
        email="missing.order.admin@example.com",
        phone_number="08000000105",
        hashed_password="hashed",
        role="admin",
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)

    token = create_access_token({"sub": admin.email, "role": admin.role})
    response = client.get(
        "/admin/orders/999999",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 404


def test_verified_pharmacist_can_mark_processing_order_ready(client, db):
    pharmacist = User(
        full_name="Ready Pharmacist",
        email="ready.pharmacist@example.com",
        phone_number="08000000201",
        hashed_password="hashed",
        role="pharmacist",
    )
    patient = User(
        full_name="Ready Patient",
        email="ready.patient@example.com",
        phone_number="08000000202",
        hashed_password="hashed",
        role="patient",
    )
    pharmacy = Pharmacy(name="Ready Pharmacy", city="Lagos")
    db.add_all([pharmacist, patient, pharmacy])
    db.commit()
    db.refresh(pharmacist)
    db.refresh(patient)
    db.refresh(pharmacy)

    profile = PharmacistProfile(
        user_id=pharmacist.id,
        pcn_number="PCN-READY-001",
        license_number="LIC-READY-001",
        license_expiry_date=date(2029, 12, 31),
        professional_document="license.pdf",
        government_id_type="NIN",
        government_id_number="12345678901",
        government_id_document="nin.pdf",
        pharmacy_id=pharmacy.id,
        professional_position="Pharmacist",
        emergency_contact_name="Ready Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000203",
        verification_status="verified",
    )
    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=2,
        status="processing",
    )
    db.add_all([profile, order])
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": pharmacist.email,
        "role": pharmacist.role,
    })
    response = client.post(
        f"/orders/{order.id}/ready",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "ready_for_delivery"
    db.refresh(order)
    assert order.status == "ready_for_delivery"


def test_pharmacist_cannot_mark_pending_order_ready(client, db):
    pharmacist = User(
        full_name="Pending Pharmacist",
        email="pending.pharmacist@example.com",
        phone_number="08000000204",
        hashed_password="hashed",
        role="pharmacist",
    )
    patient = User(
        full_name="Pending Patient",
        email="pending.patient@example.com",
        phone_number="08000000205",
        hashed_password="hashed",
        role="patient",
    )
    pharmacy = Pharmacy(name="Pending Pharmacy", city="Lagos")
    db.add_all([pharmacist, patient, pharmacy])
    db.commit()
    db.refresh(pharmacist)
    db.refresh(patient)
    db.refresh(pharmacy)

    profile = PharmacistProfile(
        user_id=pharmacist.id,
        pcn_number="PCN-PENDING-001",
        license_number="LIC-PENDING-001",
        license_expiry_date=date(2029, 12, 31),
        professional_document="license.pdf",
        government_id_type="NIN",
        government_id_number="12345678902",
        government_id_document="nin.pdf",
        pharmacy_id=pharmacy.id,
        professional_position="Pharmacist",
        emergency_contact_name="Pending Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000206",
        verification_status="verified",
    )
    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=1,
        status="pending",
    )
    db.add_all([profile, order])
    db.commit()
    db.refresh(order)

    token = create_access_token({
        "sub": pharmacist.email,
        "role": pharmacist.role,
    })
    response = client.post(
        f"/orders/{order.id}/ready",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Order is not currently being processed"
    db.refresh(order)
    assert order.status == "pending"


def test_courier_lists_available_and_assigned_deliveries(db):
    patient = User(
        full_name="Courier Queue Patient",
        email="courier.queue.patient@example.com",
        phone_number="08000000301",
        hashed_password="hashed",
        role="patient",
    )
    courier = User(
        full_name="Courier Queue",
        email="courier.queue@example.com",
        phone_number="08000000302",
        hashed_password="hashed",
        role="courier",
    )
    other_courier = User(
        full_name="Other Courier",
        email="other.courier.queue@example.com",
        phone_number="08000000303",
        hashed_password="hashed",
        role="courier",
    )
    pharmacy = Pharmacy(name="Courier Queue Pharmacy", city="Lagos")
    db.add_all([patient, courier, other_courier, pharmacy])
    db.commit()
    db.refresh(patient)
    db.refresh(courier)
    db.refresh(other_courier)
    db.refresh(pharmacy)

    available = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=1,
        status="ready_for_delivery",
    )
    assigned = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=courier.id,
        medicine_name="Amoxicillin",
        quantity=2,
        status="ready_for_delivery",
    )
    other = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=other_courier.id,
        medicine_name="Ibuprofen",
        quantity=3,
        status="out_for_delivery",
    )
    db.add_all([available, assigned, other])
    db.commit()

    orders = get_orders(db, courier)

    assert {order.id for order in orders} == {available.id, assigned.id}


def test_courier_can_view_available_or_assigned_order_only(db):
    patient = User(
        full_name="Courier Access Patient",
        email="courier.access.patient@example.com",
        phone_number="08000000304",
        hashed_password="hashed",
        role="patient",
    )
    courier = User(
        full_name="Courier Access",
        email="courier.access@example.com",
        phone_number="08000000305",
        hashed_password="hashed",
        role="courier",
    )
    other_courier = User(
        full_name="Other Access Courier",
        email="other.access.courier@example.com",
        phone_number="08000000306",
        hashed_password="hashed",
        role="courier",
    )
    pharmacy = Pharmacy(name="Courier Access Pharmacy", city="Lagos")
    db.add_all([patient, courier, other_courier, pharmacy])
    db.commit()
    db.refresh(patient)
    db.refresh(courier)
    db.refresh(other_courier)
    db.refresh(pharmacy)

    available = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol",
        quantity=1,
        status="ready_for_delivery",
    )
    assigned_to_other = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=other_courier.id,
        medicine_name="Amoxicillin",
        quantity=1,
        status="ready_for_delivery",
    )
    db.add_all([available, assigned_to_other])
    db.commit()

    assert get_order(db, available.id, courier) is not None
    assert get_order(db, assigned_to_other.id, courier) is None


def test_courier_delivery_history_returns_only_own_delivered_orders(db):
    patient = User(
        full_name="History Patient",
        email="history.patient@example.com",
        phone_number="08000000401",
        hashed_password="hashed",
        role="patient",
    )
    courier = User(
        full_name="History Courier",
        email="history.courier@example.com",
        phone_number="08000000402",
        hashed_password="hashed",
        role="courier",
    )
    other_courier = User(
        full_name="Other History Courier",
        email="other.history.courier@example.com",
        phone_number="08000000403",
        hashed_password="hashed",
        role="courier",
    )
    pharmacy = Pharmacy(name="History Pharmacy", city="Lagos")
    db.add_all([patient, courier, other_courier, pharmacy])
    db.commit()
    db.refresh(patient)
    db.refresh(courier)
    db.refresh(other_courier)
    db.refresh(pharmacy)

    delivered = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=courier.id,
        medicine_name="Amoxicillin",
        quantity=2,
        status="delivered",
    )
    active = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=courier.id,
        medicine_name="Paracetamol",
        quantity=1,
        status="out_for_delivery",
    )
    other_delivered = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=other_courier.id,
        medicine_name="Ibuprofen",
        quantity=3,
        status="delivered",
    )
    db.add_all([delivered, active, other_delivered])
    db.commit()

    from app.crud import get_courier_delivery_history
    history = get_courier_delivery_history(db, courier)

    assert [order.id for order in history] == [delivered.id]


def test_verified_courier_can_list_delivery_history_through_api(client, db):
    patient = User(
        full_name="API History Patient",
        email="api.history.patient@example.com",
        phone_number="08000000404",
        hashed_password="hashed",
        role="patient",
    )
    courier = User(
        full_name="API History Courier",
        email="api.history.courier@example.com",
        phone_number="08000000405",
        hashed_password="hashed",
        role="courier",
    )
    pharmacy = Pharmacy(name="API History Pharmacy", city="Lagos")
    db.add_all([patient, courier, pharmacy])
    db.commit()
    db.refresh(patient)
    db.refresh(courier)
    db.refresh(pharmacy)

    profile = CourierProfile(
        user_id=courier.id,
        government_id_type="NIN",
        government_id_number="12345678941",
        government_id_document="nin.pdf",
        profile_document="profile.pdf",
        vehicle_type="Motorcycle",
        vehicle_registration_number="HIS-001-XY",
        driver_license_number="DL-HISTORY-001",
        driver_license_expiry_date=date(2028, 12, 31),
        driver_license_document="license.pdf",
        delivery_coverage_area="Lagos Mainland",
        emergency_contact_name="History Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000406",
        verification_status="verified",
    )
    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy.id,
        courier_id=courier.id,
        medicine_name="Amoxicillin",
        quantity=2,
        status="delivered",
    )
    db.add_all([profile, order])
    db.commit()

    token = create_access_token({"sub": courier.email, "role": courier.role})
    response = client.get(
        "/orders/history",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["medicine_name"] == "Amoxicillin"
    assert response.json()[0]["status"] == "delivered"
