from sqlalchemy import Integer, String
from sqlalchemy.orm import DeclarativeBase, mapped_column


class Base(DeclarativeBase):
    pass


class Order(Base):
    __tablename__ = "orders"

    id = mapped_column(Integer, primary_key=True)
    # patient_id = mapped_column(Integer, nullable=False)
    # pharmacy_id = mapped_column(Integer, nullable=False)
    medicine_name = mapped_column(String, nullable=False)
    quantity = mapped_column(Integer, nullable=False)
    # created_at = mapped_column(String, nullable=False)
    # updated_at = mapped_column(String, nullable=True)
    # deleted_at = mapped_column(String, nullable=True)
    # internal_notes = mapped_column(String, nullable=True)
