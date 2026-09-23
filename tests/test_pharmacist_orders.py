from app.crud import get_order, get_orders
from app.models import Order, Pharmacy, PharmacistProfile, User


def _create_pharmacist(db, *, email, phone, pharmacy_id):
    pharmacist = User(
        full_name="Pharmacist",
        email=email,
        phone_number=phone,
        hashed_password="hashed",
        role="pharmacist",
        pharmacy_id=pharmacy_id,
    )
    db.add(pharmacist)
    db.commit()
    db.refresh(pharmacist)

    profile = PharmacistProfile(
        user_id=pharmacist.id,
        pcn_number=f"PCN-{pharmacist.id}",
        license_number=f"LIC-{pharmacist.id}",
        license_expiry_date=__import__("datetime").date(2030, 1, 1),
        professional_document="professional.pdf",
        government_id_type="NIN",
        government_id_number=f"NIN-{pharmacist.id}",
        government_id_document="id.pdf",
        pharmacy_id=pharmacy_id,
        professional_position="Pharmacist",
        emergency_contact_name="Emergency Contact",
        emergency_contact_relationship="Sibling",
        emergency_contact_phone=f"090000000{pharmacist.id}",
        verification_status="verified",
    )
    db.add(profile)
    db.commit()
    return pharmacist


def test_pharmacist_lists_orders_for_assigned_pharmacy(db):
    pharmacy_one = Pharmacy(name="Pharmacy One", city="Lagos")
    pharmacy_two = Pharmacy(name="Pharmacy Two", city="Abuja")
    patient = User(
        full_name="Patient",
        email="patient@example.com",
        phone_number="08000000001",
        hashed_password="hashed",
        role="patient",
    )
    db.add_all([pharmacy_one, pharmacy_two, patient])
    db.commit()
    db.refresh(pharmacy_one)
    db.refresh(pharmacy_two)
    db.refresh(patient)

    pharmacist = _create_pharmacist(
        db,
        email="pharmacist@example.com",
        phone="08000000002",
        pharmacy_id=pharmacy_one.id,
    )

    own_order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy_one.id,
        medicine_name="Paracetamol",
        quantity=2,
    )
    other_order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy_two.id,
        medicine_name="Amoxicillin",
        quantity=1,
    )
    db.add_all([own_order, other_order])
    db.commit()

    orders = get_orders(db, pharmacist)

    assert len(orders) == 1
    assert orders[0].id == own_order.id
    assert orders[0].medicine_name == "Paracetamol"


def test_pharmacist_cannot_view_order_from_another_pharmacy(db):
    pharmacy_one = Pharmacy(name="Pharmacy One", city="Lagos")
    pharmacy_two = Pharmacy(name="Pharmacy Two", city="Abuja")
    patient = User(
        full_name="Patient",
        email="patient2@example.com",
        phone_number="08000000003",
        hashed_password="hashed",
        role="patient",
    )
    db.add_all([pharmacy_one, pharmacy_two, patient])
    db.commit()
    db.refresh(pharmacy_one)
    db.refresh(pharmacy_two)
    db.refresh(patient)

    pharmacist = _create_pharmacist(
        db,
        email="pharmacist2@example.com",
        phone="08000000004",
        pharmacy_id=pharmacy_one.id,
    )

    order = Order(
        patient_id=patient.id,
        pharmacy_id=pharmacy_two.id,
        medicine_name="Amoxicillin",
        quantity=1,
    )
    db.add(order)
    db.commit()
    db.refresh(order)

    assert get_order(db, order.id, pharmacist) is None
