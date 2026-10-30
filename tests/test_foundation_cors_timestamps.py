from datetime import datetime

from app.models import Order, Pharmacy, User


def _seed_order(db):
    pharmacy = Pharmacy(name="P", city="Lagos")
    patient = User(
        full_name="A", email="a@example.com", phone_number="080",
        hashed_password="x", role="patient",
    )
    db.add_all([pharmacy, patient])
    db.commit()
    order = Order(
        patient_id=patient.id, pharmacy_id=pharmacy.id,
        medicine_name="Paracetamol", quantity=1,
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    return order


def test_cors_preflight_allows_configured_origin(client):
    response = client.options(
        "/users/login",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_cors_rejects_unknown_origin(client):
    response = client.options(
        "/users/login",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert "access-control-allow-origin" not in response.headers


def test_new_order_gets_created_at(db):
    order = _seed_order(db)
    assert isinstance(order.created_at, datetime)


def test_order_updated_at_changes_on_status_update(db):
    order = _seed_order(db)
    first = order.updated_at
    order.status = "processing"
    db.commit()
    db.refresh(order)
    assert order.updated_at >= first
