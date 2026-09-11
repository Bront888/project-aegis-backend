from app.models import User
from app.security import hash_password


def test_admin_can_login_through_patient_entry_point(client, db):
    admin = User(
        full_name="Test Admin",
        email="shared.admin@example.com",
        phone_number="08000000111",
        hashed_password=hash_password("password123"),
        role="admin",
        pharmacy_id=None,
    )
    db.add(admin)
    db.commit()

    response = client.post(
        "/users/login",
        json={
            "email": "shared.admin@example.com",
            "password": "password123",
            "role": "patient",
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["role"] == "admin"
    assert data["email"] == "shared.admin@example.com"
    assert data["access_token"]
