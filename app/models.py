from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import DeclarativeBase, mapped_column
# from datetime import datetime


class Base(DeclarativeBase):
    pass


class Order(Base):
    __tablename__ = "orders"

    id = mapped_column(Integer, primary_key=True)
    patient_id = mapped_column(ForeignKey("users.id"), nullable=False)
    pharmacy_id = mapped_column(ForeignKey("pharmacies.id"), nullable=False)
    medicine_name = mapped_column(String, nullable=False)
    quantity = mapped_column(Integer, nullable=False)
    # created_at = mapped_column(datetime, nullable=False, default=datetime.utcnow)
    # updated_at = mapped_column(datetime, nullable=True, onupdate=datetime.utcnow)
    # deleted_at = mapped_column(datetime, nullable=True, ondelete=datetime.utcnow)
    internal_notes = mapped_column(String, nullable=True)
    status = mapped_column(String, nullable=False, default="pending")


class Pharmacy(Base):
    __tablename__ = "pharmacies"

    id = mapped_column(Integer, primary_key=True)
    name = mapped_column(String, nullable=False)
    city = mapped_column(String, nullable=False)


class User(Base):
    __tablename__ = "users"

    id = mapped_column(Integer, primary_key=True)
    full_name = mapped_column(String, nullable=False)
    email = mapped_column(String, nullable=False, unique=True)
    phone_number = mapped_column(String, nullable=False, unique=True)
    hashed_password = mapped_column(String, nullable=False)
    role = mapped_column(String, nullable=False) # e.g., 'patient', 'pharmacist', 'courier', 'admin'
    pharmacy_id = mapped_column(ForeignKey("pharmacies.id"), nullable=True)
    # created_at = mapped_column(datetime, nullable=False, default=datetime.utcnow)