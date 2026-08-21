import os

from app.database import SessionLocal
from app.models import User
from app.security import hash_password


def seed_admin():
    db = SessionLocal()

    try:
        admin_email = os.getenv("ADMIN_EMAIL")
        admin_password = os.getenv("ADMIN_PASSWORD")
        admin_full_name = os.getenv("ADMIN_FULL_NAME")
        admin_phone_number = os.getenv("ADMIN_PHONE_NUMBER")

        if not all([
            admin_email,
            admin_password,
            admin_full_name,
            admin_phone_number,
        ]):
            raise RuntimeError(
                "ADMIN_EMAIL, ADMIN_PASSWORD, ADMIN_FULL_NAME, "
                "and ADMIN_PHONE_NUMBER must be set"
            )

        existing_admin = (
            db.query(User).filter(User.email == admin_email).first()
        )

        if existing_admin:
            print("Admin already exists")
            return

        admin = User(full_name=admin_full_name,
            email=admin_email,
            phone_number=admin_phone_number,
            hashed_password=hash_password(admin_password),
            role="admin",
            pharmacy_id=None,
            )

        db.add(admin)
        db.commit()

        print("Admin created successfully")

    finally:
        db.close()


if __name__ == "__main__":
    seed_admin()