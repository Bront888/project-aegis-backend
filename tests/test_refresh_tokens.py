from datetime import timedelta

from app.models import User
from app.security import create_access_token, create_refresh_token, hash_password


def _user(db, role="patient"):
    user = User(
        full_name="Ada", email="ada@example.com", phone_number="0801",
        hashed_password=hash_password("Passw0rd!"), role=role,
    )
    db.add(user)
    db.commit()
    return user


def _login(client):
    return client.post(
        "/users/login", json={"email": "ada@example.com", "password": "Passw0rd!"}
    )


def test_login_returns_refresh_token(client, db):
    _user(db)
    body = _login(client).json()
    assert body["access_token"] and body["refresh_token"]


def test_refresh_issues_working_new_tokens(client, db):
    _user(db)
    refresh = _login(client).json()["refresh_token"]

    response = client.post("/auth/refresh", json={"refresh_token": refresh})
    assert response.status_code == 200
    new_access = response.json()["access_token"]

    me = client.get("/users/me", headers={"Authorization": f"Bearer {new_access}"})
    assert me.status_code == 200


def test_access_token_cannot_be_used_to_refresh(client, db):
    _user(db)
    access = _login(client).json()["access_token"]
    response = client.post("/auth/refresh", json={"refresh_token": access})
    assert response.status_code == 401


def test_refresh_token_cannot_call_the_api(client, db):
    _user(db)
    refresh = _login(client).json()["refresh_token"]
    response = client.get("/users/me", headers={"Authorization": f"Bearer {refresh}"})
    assert response.status_code == 401


def test_expired_refresh_token_rejected(client, db):
    _user(db)
    expired = create_refresh_token(
        {"sub": "ada@example.com", "role": "patient", "pv": "x"}, expires_delta=timedelta(seconds=-1)
    )
    response = client.post("/auth/refresh", json={"refresh_token": expired})
    assert response.status_code == 401


def test_refresh_rejected_when_role_changed(client, db):
    user = _user(db)
    refresh = _login(client).json()["refresh_token"]
    user.role = "courier"
    db.commit()
    response = client.post("/auth/refresh", json={"refresh_token": refresh})
    assert response.status_code == 401


def test_legacy_token_without_type_still_works(client, db):
    _user(db)
    legacy = create_access_token({"sub": "ada@example.com", "role": "patient"})
    # simulate a pre-existing token that has no "type" claim
    from jose import jwt
    from app.config import SECRET_KEY, ALGORITHM
    claims = jwt.decode(legacy, SECRET_KEY, algorithms=[ALGORITHM])
    claims.pop("type")
    old = jwt.encode(claims, SECRET_KEY, algorithm=ALGORITHM)
    assert client.get("/users/me", headers={"Authorization": f"Bearer {old}"}).status_code == 200


def test_login_without_role_uses_account_role(client, db):
    _user(db)
    body = _login(client).json()
    assert body["role"] == "patient"


def test_login_with_wrong_role_still_rejected(client, db):
    _user(db)
    response = client.post(
        "/users/login",
        json={"email": "ada@example.com", "password": "Passw0rd!", "role": "admin"},
    )
    assert response.status_code == 401
