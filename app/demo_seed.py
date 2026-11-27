"""Demo data for STAGING only (16 Nov): one pharmacy in Otukpo with stock,
and three demo accounts, so the whole order flow can be shown end to end.
25 Nov: two demo orders for the admin Dispatch and Courier payouts screens
(one paid and waiting for the demo rider, one delivered by the demo rider).
Their payments are marked provider "demo": no money moved and Paystack was
not called.

Runs from start.sh when DEMO_SEED=true. Refuses to run in production.
Idempotent: running it again changes nothing. Passwords come from
DEMO_PASSWORD (set in Render, never in the repo) and are never printed.
Every name says "Demo" so nobody mistakes it for real data.
"""

import os
import sys
from datetime import date
from types import SimpleNamespace

from app import config
from app.database import SessionLocal
from app.models import (
    CourierProfile, Lga, Medicine, PharmacistProfile, Pharmacy, PharmacyInventory,
    PharmacyServiceArea, State, Town, User,
)
from app.security import hash_password

PHARMACY = "OSBRONT Demo Pharmacy"
# (name, strength, form, pack, category, requires_prescription, price_kobo, stock)
MEDICINES = [
    ("Paracetamol", "500mg", "Tablet", "Pack of 12 tablets", "Pain and fever", False, 50000, 200),
    ("Ibuprofen", "400mg", "Tablet", "Pack of 10 tablets", "Pain and fever", False, 80000, 120),
    ("Vitamin C", "1000mg", "Tablet", "Tube of 20 effervescent tablets", "Vitamins", False, 150000, 60),
    ("Oral Rehydration Salts", "20.5g", "Sachet", "Pack of 5 sachets", "Stomach", False, 60000, 80),
    ("Loratadine", "10mg", "Tablet", "Pack of 10 tablets", "Allergy", False, 90000, 4),
    ("Artemether/Lumefantrine", "20mg/120mg", "Tablet", "Pack of 24 tablets", "Malaria", True, 250000, 40),
    ("Amoxicillin", "500mg", "Capsule", "Pack of 21 capsules", "Infections", True, 200000, 35),
    ("Metformin", "500mg", "Tablet", "Pack of 28 tablets", "Diabetes", True, 180000, 50),
    ("Amlodipine", "5mg", "Tablet", "Pack of 28 tablets", "Hypertension", True, 160000, 45),
    ("Zinc Sulphate", "20mg", "Tablet", "Pack of 10 tablets", "Vitamins", False, 70000, 3),
]
ACCOUNTS = [
    ("patient", "demo.patient@osbront.test", "Demo Patient", "+2348000000001"),
    ("pharmacist", "demo.pharmacist@osbront.test", "Demo Pharmacist", "+2348000000002"),
    ("courier", "demo.rider@osbront.test", "Demo Rider", "+2348000000003"),
]


def otukpo(db) -> tuple[State, Lga, Town] | None:
    state = db.query(State).filter(State.name == "Benue").first()
    lga = db.query(Lga).filter(Lga.state_id == state.id, Lga.name == "Oturkpo").first() if state else None
    town = (db.query(Town).filter(Town.lga_id == lga.id, Town.normalised_name == "otukpo").first()
            if lga else None)
    return (state, lga, town) if town else None


def seed() -> None:
    if config.APP_ENV == "production":
        print("Demo seed refused: APP_ENV is production")
        sys.exit(1)
    password = os.getenv("DEMO_PASSWORD", "")
    if len(password) < 12:
        print("Demo seed skipped: set DEMO_PASSWORD (12+ characters)")
        return
    db = SessionLocal()
    try:
        place = otukpo(db)
        if place is None:
            print("Demo seed skipped: town list not loaded")
            return
        state, lga, town = place
        pharmacy = db.query(Pharmacy).filter(Pharmacy.name == PHARMACY).first()
        if pharmacy is None:
            pharmacy = Pharmacy(name=PHARMACY, city=town.name, street_address="Demo address, Hospital Road",
                                state_id=state.id, lga_id=lga.id, town_id=town.id)
            db.add(pharmacy)
            db.flush()
            db.add(PharmacyServiceArea(pharmacy_id=pharmacy.id, town=town.normalised_name,
                                       display_name=town.name, town_id=town.id))
        for name, strength, form, pack, category, rx, price, stock in MEDICINES:
            med = (db.query(Medicine)
                   .filter(Medicine.name == name, Medicine.strength == strength, Medicine.dosage_form == form)
                   .first())
            if med is None:
                med = Medicine(name=name, strength=strength, dosage_form=form, pack=pack, category=category,
                               requires_prescription=rx, description="Demo item for the staging test site.")
                db.add(med)
                db.flush()
            inv = (db.query(PharmacyInventory)
                   .filter(PharmacyInventory.pharmacy_id == pharmacy.id, PharmacyInventory.medicine_id == med.id)
                   .first())
            if inv is None:
                db.add(PharmacyInventory(pharmacy_id=pharmacy.id, medicine_id=med.id, price_kobo=price,
                                         stock_quantity=stock, is_available=True))
        for role, email, name, phone in ACCOUNTS:
            if db.query(User).filter(User.email == email).first() is not None:
                continue
            user = User(full_name=name, email=email, phone_number=phone, hashed_password=hash_password(password),
                        role=role, state_id=state.id, lga_id=lga.id, town_id=town.id,
                        pharmacy_id=pharmacy.id if role == "pharmacist" else None)
            db.add(user)
            db.flush()
            if role == "pharmacist":
                db.add(PharmacistProfile(
                    user_id=user.id, pcn_number="DEMO-PCN", license_number="DEMO-LICENCE",
                    license_expiry_date=date(2030, 12, 31), professional_document="demo",
                    government_id_type="NIN", government_id_number="DEMO", government_id_document="demo",
                    pharmacy_id=pharmacy.id, professional_position="Superintendent Pharmacist",
                    emergency_contact_name="Demo", emergency_contact_relationship="Demo",
                    emergency_contact_phone="+2348000000009", verification_status="verified"))
            if role == "courier":
                db.add(CourierProfile(
                    user_id=user.id, government_id_type="NIN", government_id_number="DEMO-RIDER",
                    government_id_document="demo", profile_document="demo", vehicle_type="Motorcycle",
                    vehicle_registration_number="DEMO-001", driver_license_number="DEMO-DL",
                    driver_license_expiry_date=date(2030, 12, 31), driver_license_document="demo",
                    delivery_coverage_area="Otukpo", emergency_contact_name="Demo",
                    emergency_contact_relationship="Demo", emergency_contact_phone="+2348000000009",
                    verification_status="verified"))
        db.commit()
        demo_orders(db, pharmacy, town)
        print("Demo seed: done")
    finally:
        db.close()


DEMO_ORDERS = [
    # (marker in the address, items, final state)
    ("DEMO ORDER 1", [("Paracetamol", 2), ("Vitamin C", 1)], "ready_for_delivery"),
    ("DEMO ORDER 2", [("Ibuprofen", 1), ("Oral Rehydration Salts", 2)], "delivered"),
]


def demo_orders(db, pharmacy: Pharmacy, town: Town) -> None:
    """Paid demo orders through the real checkout and delivery code, so fees,
    stock and the rider's ledger are exactly what the app would produce."""
    from app.checkout import CheckoutError, create_checkout
    from app.deliveries import complete, delivery_code
    from app.models import Order, Payment

    patient = db.query(User).filter(User.email == ACCOUNTS[0][1]).first()
    rider = db.query(User).filter(User.email == ACCOUNTS[2][1]).first()
    if patient is None or rider is None:
        return
    for marker, lines, final in DEMO_ORDERS:
        address = f"{marker}, 1 Demo Street (not a real address)"
        if db.query(Order.id).filter(Order.delivery_address == address).first():
            continue
        items = []
        for name, qty in lines:
            med = db.query(Medicine).filter(Medicine.name == name).first()
            if med is None:
                return
            items.append(SimpleNamespace(medicine_id=med.id, quantity=qty))
        try:
            order = create_checkout(db, patient, pharmacy.id, address, items,
                                    delivery_town_id=town.id, delivery_town=town.name)
        except CheckoutError as e:  # e.g. the demo pharmacist closed the pharmacy
            db.rollback()
            print(f"Demo seed: {marker} skipped ({e.code})")
            continue
        db.add(Payment(order_id=order.id, patient_id=patient.id, amount_kobo=order.total_kobo, currency="NGN",
                       status="successful", provider="demo", provider_reference=f"DEMO-SEED-{order.id}",
                       idempotency_key=f"demo-seed-{order.id}"))
        order.status = "ready_for_delivery"
        order.courier_id = rider.id
        if final == "delivered":
            order.status = "out_for_delivery"
            db.flush()
            complete(db, order, delivery_code(order))
        db.commit()


if __name__ == "__main__":
    seed()
