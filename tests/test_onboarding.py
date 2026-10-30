from app.crud import create_courier, create_pharmacist
from app.models import CourierProfile, User, Pharmacy, PharmacistProfile
from app.schemas import CourierCreate, PharmacistCreate



def test_create_pharmacist_successfully(db):
    pharmacy = Pharmacy(
        name="Aegis Pharmacy",
        city="Lagos",
    )

    db.add(pharmacy)
    db.commit()
    db.refresh(pharmacy)

    pharmacist_data = PharmacistCreate(
        full_name="Test Pharmacist",
        email="pharmacist@example.com",
        phone_number="08000000001",
        password="password123",
        date_of_birth="1995-01-01",
        residential_address="Lagos",
        pcn_number="PCN-TEST-001",
        license_number="LIC-TEST-001",
        license_expiry_date="2027-12-31",
        professional_document="professional.pdf",
        government_id_type="NIN",
        government_id_number="12345678901",
        government_id_document="nin.pdf",
        pharmacy_id=pharmacy.id,
        professional_position="Pharmacist",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000002",
    )

    user = create_pharmacist(db, pharmacist_data)

    assert user is not None
    assert user.role == "pharmacist"
    assert user.email == "pharmacist@example.com"
    assert user.hashed_password != "password123"

    profile = (
        db.query(PharmacistProfile)
        .filter(PharmacistProfile.user_id == user.id)
        .first()
    )

    assert profile is not None
    assert profile.pharmacy_id == pharmacy.id
    assert profile.pcn_number == "PCN-TEST-001"
    assert profile.verification_status == "pending"


def test_create_pharmacist_requires_existing_pharmacy(db):
    pharmacist_data = PharmacistCreate(
        full_name="Test Pharmacist",
        email="pharmacist2@example.com",
        phone_number="08000000003",
        password="password123",
        date_of_birth="1995-01-01",
        residential_address="Lagos",
        pcn_number="PCN-TEST-002",
        license_number="LIC-TEST-002",
        license_expiry_date="2027-12-31",
        professional_document="professional.pdf",
        government_id_type="NIN",
        government_id_number="12345678902",
        government_id_document="nin.pdf",
        pharmacy_id=999,
        professional_position="Pharmacist",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000004",
    )

    result = create_pharmacist(db, pharmacist_data)

    assert result == "pharmacy_not_found"

    user = (
        db.query(User)
        .filter(User.email == "pharmacist2@example.com")
        .first()
    )

    assert user is None


def test_register_pharmacist_through_api(client, db):
    pharmacy = Pharmacy(
        name="Aegis Pharmacy",
        city="Lagos",
    )

    db.add(pharmacy)
    db.commit()
    db.refresh(pharmacy)

    response = client.post(
        "/users/register/pharmacist",
        json={
            "full_name": "API Pharmacist",
            "email": "api.pharmacist@example.com",
            "phone_number": "08000000010",
            "password": "password123",
            "date_of_birth": "1995-01-01",
            "residential_address": "Lagos",
            "pcn_number": "PCN-API-001",
            "license_number": "LIC-API-001",
            "license_expiry_date": "2027-12-31",
            "professional_document": "professional.pdf",
            "government_id_type": "NIN",
            "government_id_number": "12345678910",
            "government_id_document": "nin.pdf",
            "pharmacy_id": pharmacy.id,
            "professional_position": "Pharmacist",
            "emergency_contact_name": "Emergency Contact",
            "emergency_contact_relationship": "Sibling",
            "emergency_contact_phone": "08000000011",
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["full_name"] == "API Pharmacist"
    assert data["email"] == "api.pharmacist@example.com"
    assert data["phone_number"] == "08000000010"
    assert data["role"] == "pharmacist"

    assert "password" not in data
    assert "hashed_password" not in data

    user = (
        db.query(User)
        .filter(User.email == "api.pharmacist@example.com")
        .first()
    )

    assert user is not None

    profile = (
        db.query(PharmacistProfile)
        .filter(PharmacistProfile.user_id == user.id)
        .first()
    )

    assert profile is not None
    assert profile.pharmacy_id == pharmacy.id
    assert profile.verification_status == "pending"


def test_create_pharmacist_rejects_duplicate_email(db):
    pharmacy = Pharmacy(
        name="Aegis Pharmacy",
        city="Lagos",
    )

    db.add(pharmacy)
    db.commit()
    db.refresh(pharmacy)

    first_pharmacist = PharmacistCreate(
        full_name="First Pharmacist",
        email="duplicate@example.com",
        phone_number="08000000005",
        password="password123",
        date_of_birth="1995-01-01",
        residential_address="Lagos",
        pcn_number="PCN-TEST-003",
        license_number="LIC-TEST-003",
        license_expiry_date="2027-12-31",
        professional_document="professional.pdf",
        government_id_type="NIN",
        government_id_number="12345678903",
        government_id_document="nin.pdf",
        pharmacy_id=pharmacy.id,
        professional_position="Pharmacist",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000005",
    )

    first_user = create_pharmacist(db, first_pharmacist)

    assert first_user is not None

    second_pharmacist = PharmacistCreate(
        full_name="Second Pharmacist",
        email="duplicate@example.com",
        phone_number="08000000006",
        password="password123",
        date_of_birth="1996-01-01",
        residential_address="Lagos",
        pcn_number="PCN-TEST-004",
        license_number="LIC-TEST-004",
        license_expiry_date="2028-12-31",
        professional_document="professional2.pdf",
        government_id_type="NIN",
        government_id_number="12345678904",
        government_id_document="nin2.pdf",
        pharmacy_id=pharmacy.id,
        professional_position="Pharmacist",
        emergency_contact_name="Emergency Contact 2",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000006",
    )

    result = create_pharmacist(db, second_pharmacist)

    assert result == "user_or_profile_exists"

    users = (
        db.query(User)
        .filter(User.email == "duplicate@example.com")
        .all()
    )

    assert len(users) == 1

def test_register_pharmacist_with_invalid_pharmacy(client):
    response = client.post(
        "/users/register/pharmacist",
        json={
            "full_name": "Invalid Pharmacy Pharmacist",
            "email": "invalid.pharmacy@example.com",
            "phone_number": "08000000012",
            "password": "password123",
            "date_of_birth": "1995-01-01",
            "residential_address": "Lagos",
            "pcn_number": "PCN-API-002",
            "license_number": "LIC-API-002",
            "license_expiry_date": "2027-12-31",
            "professional_document": "professional.pdf",
            "government_id_type": "NIN",
            "government_id_number": "12345678911",
            "government_id_document": "nin.pdf",
            "pharmacy_id": 99999,
            "professional_position": "Pharmacist",
            "emergency_contact_name": "Emergency Contact",
            "emergency_contact_relationship": "Sibling",
            "emergency_contact_phone": "08000000013",
        },
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Pharmacy not found"

def test_register_pharmacist_with_duplicate_email(client, db):
    pharmacy = Pharmacy(
        name="Aegis Pharmacy",
        city="Lagos",
    )

    db.add(pharmacy)
    db.commit()
    db.refresh(pharmacy)

    first_response = client.post(
        "/users/register/pharmacist",
        json={
            "full_name": "First Pharmacist",
            "email": "duplicate.api@example.com",
            "phone_number": "08000000014",
            "password": "password123",
            "date_of_birth": "1995-01-01",
            "residential_address": "Lagos",
            "pcn_number": "PCN-API-003",
            "license_number": "LIC-API-003",
            "license_expiry_date": "2027-12-31",
            "professional_document": "professional.pdf",
            "government_id_type": "NIN",
            "government_id_number": "12345678912",
            "government_id_document": "nin.pdf",
            "pharmacy_id": pharmacy.id,
            "professional_position": "Pharmacist",
            "emergency_contact_name": "Emergency Contact",
            "emergency_contact_relationship": "Sibling",
            "emergency_contact_phone": "08000000014",
        },
    )

    assert first_response.status_code == 201

    second_response = client.post(
        "/users/register/pharmacist",
        json={
            "full_name": "Second Pharmacist",
            "email": "duplicate.api@example.com",
            "phone_number": "08000000015",
            "password": "password123",
            "date_of_birth": "1996-01-01",
            "residential_address": "Lagos",
            "pcn_number": "PCN-API-004",
            "license_number": "LIC-API-004",
            "license_expiry_date": "2028-12-31",
            "professional_document": "professional2.pdf",
            "government_id_type": "NIN",
            "government_id_number": "12345678913",
            "government_id_document": "nin2.pdf",
            "pharmacy_id": pharmacy.id,
            "professional_position": "Pharmacist",
            "emergency_contact_name": "Emergency Contact 2",
            "emergency_contact_relationship": "Sibling",
            "emergency_contact_phone": "08000000015",
        },
    )

    assert second_response.status_code == 409
    assert (
        second_response.json()["detail"]
        == "User or professional credentials already registered"
    )


def test_create_courier_successfully(db):
    courier_data = CourierCreate(
        full_name="Test Courier",
        email="courier@example.com",
        phone_number="08000000007",
        password="password123",
        date_of_birth="1998-01-01",
        residential_address="Lagos",
        government_id_type="NIN",
        government_id_number="12345678905",
        government_id_document="nin.pdf",
        profile_document="profile.pdf",
        vehicle_type="Motorcycle",
        vehicle_registration_number="ABC-456-XY",
        driver_license_number="DL-TEST-002",
        driver_license_expiry_date="2028-06-30",
        driver_license_document="license.pdf",
        delivery_coverage_area="Lagos Mainland",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000007",
    )

    user = create_courier(db, courier_data)

    assert user is not None
    assert user.role == "courier"
    assert user.email == "courier@example.com"
    assert user.pharmacy_id is None
    assert user.hashed_password != "password123"

    profile = (
        db.query(CourierProfile)
        .filter(CourierProfile.user_id == user.id)
        .first()
    )

    assert profile is not None
    assert profile.driver_license_number == "DL-TEST-002"
    assert profile.vehicle_type == "Motorcycle"
    assert profile.delivery_coverage_area == "Lagos Mainland"


def test_create_courier_rejects_duplicate_driver_license(db):
    first_courier = CourierCreate(
        full_name="First Courier",
        email="courier1@example.com",
        phone_number="08000000008",
        password="password123",
        date_of_birth="1998-01-01",
        residential_address="Lagos",
        government_id_type="NIN",
        government_id_number="12345678906",
        government_id_document="nin1.pdf",
        profile_document="profile1.pdf",
        vehicle_type="Motorcycle",
        vehicle_registration_number="ABC-789-XY",
        driver_license_number="DL-TEST-003",
        driver_license_expiry_date="2028-06-30",
        driver_license_document="license1.pdf",
        delivery_coverage_area="Lagos Mainland",
        emergency_contact_name="Emergency Contact 1",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000008",
    )

    first_user = create_courier(db, first_courier)

    assert first_user is not None

    second_courier = CourierCreate(
        full_name="Second Courier",
        email="courier2@example.com",
        phone_number="08000000009",
        password="password123",
        date_of_birth="1999-01-01",
        residential_address="Lagos",
        government_id_type="NIN",
        government_id_number="12345678907",
        government_id_document="nin2.pdf",
        profile_document="profile2.pdf",
        vehicle_type="Motorcycle",
        vehicle_registration_number="XYZ-123-AB",
        driver_license_number="DL-TEST-003",
        driver_license_expiry_date="2029-06-30",
        driver_license_document="license2.pdf",
        delivery_coverage_area="Lagos Island",
        emergency_contact_name="Emergency Contact 2",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone="08000000009",
    )

    result = create_courier(db, second_courier)

    assert result == "user_or_profile_exists"

    users = (
        db.query(User)
        .filter(User.email.in_([
            "courier1@example.com",
            "courier2@example.com",
        ]))
        .all()
    )

    assert len(users) == 1
    assert users[0].email == "courier1@example.com"


def test_register_courier_through_api(client, db):
    response = client.post(
        "/users/register/courier",
        json={
            "full_name": "API Courier",
            "email": "api.courier@example.com",
            "phone_number": "08000000016",
            "password": "password123",
            "date_of_birth": "1998-01-01",
            "residential_address": "Lagos",
            "government_id_type": "NIN",
            "government_id_number": "12345678914",
            "government_id_document": "nin.pdf",
            "profile_document": "profile.pdf",
            "vehicle_type": "Motorcycle",
            "vehicle_registration_number": "ABC-API-001",
            "driver_license_number": "DL-API-001",
            "driver_license_expiry_date": "2028-06-30",
            "driver_license_document": "license.pdf",
            "delivery_coverage_area": "Lagos Mainland",
            "emergency_contact_name": "Emergency Contact",
            "emergency_contact_relationship": "Sibling",
            "emergency_contact_phone": "08000000016",
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["full_name"] == "API Courier"
    assert data["email"] == "api.courier@example.com"
    assert data["phone_number"] == "08000000016"
    assert data["role"] == "courier"

    assert "password" not in data
    assert "hashed_password" not in data

    user = (
        db.query(User)
        .filter(User.email == "api.courier@example.com")
        .first()
    )

    assert user is not None
    assert user.role == "courier"
    assert user.pharmacy_id is None

    profile = (
        db.query(CourierProfile)
        .filter(CourierProfile.user_id == user.id)
        .first()
    )

    assert profile is not None
    assert profile.driver_license_number == "DL-API-001"
    assert profile.vehicle_type == "Motorcycle"
    assert profile.delivery_coverage_area == "Lagos Mainland"
    assert profile.verification_status == "pending"


def test_register_courier_with_duplicate_driver_license(client):
    first_response = client.post(
        "/users/register/courier",
        json={
            "full_name": "First API Courier",
            "email": "first.api.courier@example.com",
            "phone_number": "08000000017",
            "password": "password123",
            "date_of_birth": "1998-01-01",
            "residential_address": "Lagos",
            "government_id_type": "NIN",
            "government_id_number": "12345678915",
            "government_id_document": "nin1.pdf",
            "profile_document": "profile1.pdf",
            "vehicle_type": "Motorcycle",
            "vehicle_registration_number": "ABC-API-002",
            "driver_license_number": "DL-API-002",
            "driver_license_expiry_date": "2028-06-30",
            "driver_license_document": "license1.pdf",
            "delivery_coverage_area": "Lagos Mainland",
            "emergency_contact_name": "Emergency Contact 1",
            "emergency_contact_relationship": "Sibling",
            "emergency_contact_phone": "08000000017",
        },
    )

    assert first_response.status_code == 201

    second_response = client.post(
        "/users/register/courier",
        json={
            "full_name": "Second API Courier",
            "email": "second.api.courier@example.com",
            "phone_number": "08000000018",
            "password": "password123",
            "date_of_birth": "1999-01-01",
            "residential_address": "Lagos",
            "government_id_type": "NIN",
            "government_id_number": "12345678916",
            "government_id_document": "nin2.pdf",
            "profile_document": "profile2.pdf",
            "vehicle_type": "Motorcycle",
            "vehicle_registration_number": "XYZ-API-002",
            "driver_license_number": "DL-API-002",
            "driver_license_expiry_date": "2029-06-30",
            "driver_license_document": "license2.pdf",
            "delivery_coverage_area": "Lagos Island",
            "emergency_contact_name": "Emergency Contact 2",
            "emergency_contact_relationship": "Sibling",
            "emergency_contact_phone": "08000000018",
        },
    )

    assert second_response.status_code == 409
    assert (
        second_response.json()["detail"]
        == "User or professional credentials already registered"
    )


def test_pending_pharmacist_can_login_to_see_application_status(client, db):
    pharmacy = Pharmacy(
        name="Verification Pharmacy",
        city="Lagos",
    )

    db.add(pharmacy)
    db.commit()
    db.refresh(pharmacy)

    registration = client.post(
        "/users/register/pharmacist",
        json={
            "full_name": "Pending Pharmacist",
            "email": "pending.pharmacist@example.com",
            "phone_number": "08000000020",
            "password": "password123",
            "date_of_birth": "1995-01-01",
            "residential_address": "Lagos",
            "pcn_number": "PCN-VERIFY-001",
            "license_number": "LIC-VERIFY-001",
            "license_expiry_date": "2027-12-31",
            "professional_document": "professional.pdf",
            "government_id_type": "NIN",
            "government_id_number": "12345678918",
            "government_id_document": "nin.pdf",
            "pharmacy_id": pharmacy.id,
            "professional_position": "Pharmacist",
            "emergency_contact_name": "Emergency Contact",
            "emergency_contact_relationship": "Sibling",
            "emergency_contact_phone": "08000000020",
        },
    )

    assert registration.status_code == 201

    login = client.post(
        "/users/login",
        json={
            "email": "pending.pharmacist@example.com",
            "password": "password123",
            "role": "pharmacist",
        },
    )

    assert login.status_code == 200
    assert login.json()["role"] == "pharmacist"

    me = client.get(
        "/users/me",
        headers={"Authorization": f"Bearer {login.json()['access_token']}"},
    )
    assert me.json()["verification_status"] == "pending"


def test_verified_pharmacist_can_login_as_pharmacist(client, db):
    pharmacy = Pharmacy(
        name="Verified Pharmacy",
        city="Lagos",
    )

    db.add(pharmacy)
    db.commit()
    db.refresh(pharmacy)

    registration = client.post(
        "/users/register/pharmacist",
        json={
            "full_name": "Verified Pharmacist",
            "email": "verified.pharmacist@example.com",
            "phone_number": "08000000021",
            "password": "password123",
            "date_of_birth": "1995-01-01",
            "residential_address": "Lagos",
            "pcn_number": "PCN-VERIFY-002",
            "license_number": "LIC-VERIFY-002",
            "license_expiry_date": "2027-12-31",
            "professional_document": "professional.pdf",
            "government_id_type": "NIN",
            "government_id_number": "12345678919",
            "government_id_document": "nin.pdf",
            "pharmacy_id": pharmacy.id,
            "professional_position": "Pharmacist",
            "emergency_contact_name": "Emergency Contact",
            "emergency_contact_relationship": "Sibling",
            "emergency_contact_phone": "08000000021",
        },
    )

    assert registration.status_code == 201

    user = (
        db.query(User)
        .filter(User.email == "verified.pharmacist@example.com")
        .first()
    )

    profile = (
        db.query(PharmacistProfile)
        .filter(PharmacistProfile.user_id == user.id)
        .first()
    )

    profile.verification_status = "verified"
    db.commit()

    login = client.post(
        "/users/login",
        json={
            "email": "verified.pharmacist@example.com",
            "password": "password123",
            "role": "pharmacist",
        },
    )

    assert login.status_code == 200

    data = login.json()

    assert data["email"] == "verified.pharmacist@example.com"
    assert data["role"] == "pharmacist"
    assert data["token_type"] == "bearer"
    assert data["access_token"]


def test_pharmacist_cannot_login_as_patient(client, db):
    pharmacy = Pharmacy(
        name="Role Test Pharmacy",
        city="Lagos",
    )

    db.add(pharmacy)
    db.commit()
    db.refresh(pharmacy)

    registration = client.post(
        "/users/register/pharmacist",
        json={
            "full_name": "Role Test Pharmacist",
            "email": "role.pharmacist@example.com",
            "phone_number": "08000000022",
            "password": "password123",
            "date_of_birth": "1995-01-01",
            "residential_address": "Lagos",
            "pcn_number": "PCN-ROLE-001",
            "license_number": "LIC-ROLE-001",
            "license_expiry_date": "2027-12-31",
            "professional_document": "professional.pdf",
            "government_id_type": "NIN",
            "government_id_number": "12345678920",
            "government_id_document": "nin.pdf",
            "pharmacy_id": pharmacy.id,
            "professional_position": "Pharmacist",
            "emergency_contact_name": "Emergency Contact",
            "emergency_contact_relationship": "Sibling",
            "emergency_contact_phone": "08000000022",
        },
    )

    assert registration.status_code == 201

    user = (
        db.query(User)
        .filter(User.email == "role.pharmacist@example.com")
        .first()
    )

    profile = (
        db.query(PharmacistProfile)
        .filter(PharmacistProfile.user_id == user.id)
        .first()
    )

    profile.verification_status = "verified"
    db.commit()

    login = client.post(
        "/users/login",
        json={
            "email": "role.pharmacist@example.com",
            "password": "password123",
            "role": "patient",
        },
    )

    assert login.status_code == 401
    assert login.json()["detail"] == "Invalid email or password"


def test_pending_courier_can_login_for_onboarding(client, db):
    registration = client.post(
        "/users/register/courier",
        json={
            "full_name": "Pending Courier",
            "email": "pending.courier@example.com",
            "phone_number": "08000000023",
            "password": "password123",
            "date_of_birth": "1998-01-01",
            "residential_address": "Lagos",
            "government_id_type": "NIN",
            "government_id_number": "12345678921",
            "government_id_document": "nin.pdf",
            "profile_document": "profile.pdf",
            "vehicle_type": "Motorcycle",
            "vehicle_registration_number": "ABC-PENDING-001",
            "driver_license_number": "DL-PENDING-001",
            "driver_license_expiry_date": "2028-06-30",
            "driver_license_document": "license.pdf",
            "delivery_coverage_area": "Lagos Mainland",
            "emergency_contact_name": "Emergency Contact",
            "emergency_contact_relationship": "Sibling",
            "emergency_contact_phone": "08000000023",
        },
    )

    assert registration.status_code == 201

    login = client.post(
        "/users/login",
        json={
            "email": "pending.courier@example.com",
            "password": "password123",
            "role": "courier",
        },
    )

    assert login.status_code == 200
    assert login.json()["role"] == "courier"
    assert login.json()["access_token"]


def test_verified_courier_can_login_as_courier(client, db):
    registration = client.post(
        "/users/register/courier",
        json={
            "full_name": "Verified Courier",
            "email": "verified.courier@example.com",
            "phone_number": "08000000024",
            "password": "password123",
            "date_of_birth": "1998-01-01",
            "residential_address": "Lagos",
            "government_id_type": "NIN",
            "government_id_number": "12345678922",
            "government_id_document": "nin.pdf",
            "profile_document": "profile.pdf",
            "vehicle_type": "Motorcycle",
            "vehicle_registration_number": "ABC-VERIFIED-001",
            "driver_license_number": "DL-VERIFIED-001",
            "driver_license_expiry_date": "2028-06-30",
            "driver_license_document": "license.pdf",
            "delivery_coverage_area": "Lagos Mainland",
            "emergency_contact_name": "Emergency Contact",
            "emergency_contact_relationship": "Sibling",
            "emergency_contact_phone": "08000000024",
        },
    )

    assert registration.status_code == 201

    user = (
        db.query(User)
        .filter(User.email == "verified.courier@example.com")
        .first()
    )

    profile = (
        db.query(CourierProfile)
        .filter(CourierProfile.user_id == user.id)
        .first()
    )

    profile.verification_status = "verified"
    db.commit()

    login = client.post(
        "/users/login",
        json={
            "email": "verified.courier@example.com",
            "password": "password123",
            "role": "courier",
        },
    )

    assert login.status_code == 200

    data = login.json()

    assert data["email"] == "verified.courier@example.com"
    assert data["role"] == "courier"
    assert data["token_type"] == "bearer"
    assert data["access_token"]
    


def test_courier_can_read_own_profile_through_api(client, db):
    registration = client.post(
        "/users/register/courier",
        json={
            "full_name": "Profile Courier",
            "email": "profile.courier@example.com",
            "phone_number": "08000000018",
            "password": "password123",
            "date_of_birth": "1998-01-01",
            "residential_address": "Lagos",
            "government_id_type": "NIN",
            "government_id_number": "12345678918",
            "government_id_document": "nin.pdf",
            "profile_document": "profile.pdf",
            "vehicle_type": "Motorcycle",
            "vehicle_registration_number": "ABC-PROFILE-001",
            "driver_license_number": "DL-PROFILE-001",
            "driver_license_expiry_date": "2028-06-30",
            "driver_license_document": "license.pdf",
            "delivery_coverage_area": "Lagos Mainland",
            "emergency_contact_name": "Profile Contact",
            "emergency_contact_relationship": "Sibling",
            "emergency_contact_phone": "08000000019",
        },
    )
    assert registration.status_code == 201

    login = client.post(
        "/users/login",
        json={
            "email": "profile.courier@example.com",
            "password": "password123",
            "role": "courier",
        },
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    response = client.get("/users/me/courier-profile", headers=headers)

    assert response.status_code == 200
    data = response.json()
    assert data["user_id"] == registration.json()["id"]
    assert data["vehicle_type"] == "Motorcycle"
    assert data["vehicle_registration_number"] == "ABC-PROFILE-001"
    assert data["delivery_coverage_area"] == "Lagos Mainland"
    assert data["emergency_contact_name"] == "Profile Contact"
    assert data["verification_status"] == "pending"
