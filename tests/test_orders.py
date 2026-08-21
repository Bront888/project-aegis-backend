from app.crud import get_orders, get_order, update_order, delete_order
from app.models import User, Order, Pharmacy
from app.schemas import MedicineOrder
from app.security import create_access_token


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

    token = create_access_token({"sub": patient.email})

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

    token = create_access_token({"sub": admin.email})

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

    token = create_access_token({"sub": patient.email})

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

    token = create_access_token({"sub": patient_one.email})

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

    token = create_access_token({"sub": admin.email})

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

    token = create_access_token({"sub": admin.email})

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

    token = create_access_token({"sub": admin.email})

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

    token = create_access_token({"sub": patient.email})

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

    token = create_access_token({"sub": patient.email})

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

    token = create_access_token({"sub": patient.email})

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

    token = create_access_token({"sub": patient_two.email})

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

    token = create_access_token({"sub": patient.email})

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
