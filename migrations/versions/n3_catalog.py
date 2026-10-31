"""add medicine catalog, pharmacy inventory and medicine audit

Revision ID: n3_catalog
Revises: n2_password_reset_codes
Create Date: 2026-10-31
"""

from alembic import op
import sqlalchemy as sa


revision = "n3_catalog"
down_revision = "n2_password_reset_codes"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "medicines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("generic_name", sa.String(), nullable=True),
        sa.Column("category", sa.String(), nullable=False, server_default="General"),
        sa.Column("strength", sa.String(), nullable=False, server_default=""),
        sa.Column("dosage_form", sa.String(), nullable=False, server_default=""),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("requires_prescription", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("name", "strength", "dosage_form", name="uq_medicine_identity"),
    )
    op.create_index("ix_medicines_name", "medicines", ["name"])

    op.create_table(
        "pharmacy_inventory",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("pharmacy_id", sa.Integer(), sa.ForeignKey("pharmacies.id"), nullable=False),
        sa.Column("medicine_id", sa.Integer(), sa.ForeignKey("medicines.id"), nullable=False),
        sa.Column("price_kobo", sa.Integer(), nullable=False),
        sa.Column("stock_quantity", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_available", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("pharmacy_id", "medicine_id", name="uq_inventory_pharmacy_medicine"),
        sa.CheckConstraint("price_kobo > 0", name="ck_inventory_price_positive"),
        sa.CheckConstraint("stock_quantity >= 0", name="ck_inventory_stock_non_negative"),
    )
    op.create_index("ix_pharmacy_inventory_pharmacy_id", "pharmacy_inventory", ["pharmacy_id"])
    op.create_index("ix_pharmacy_inventory_medicine_id", "pharmacy_inventory", ["medicine_id"])

    op.create_table(
        "medicine_audits",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("medicine_id", sa.Integer(), sa.ForeignKey("medicines.id"), nullable=False),
        sa.Column("changed_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("field", sa.String(), nullable=False),
        sa.Column("old_value", sa.String(), nullable=True),
        sa.Column("new_value", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_medicine_audits_medicine_id", "medicine_audits", ["medicine_id"])


def downgrade():
    op.drop_index("ix_medicine_audits_medicine_id", table_name="medicine_audits")
    op.drop_table("medicine_audits")
    op.drop_index("ix_pharmacy_inventory_medicine_id", table_name="pharmacy_inventory")
    op.drop_index("ix_pharmacy_inventory_pharmacy_id", table_name="pharmacy_inventory")
    op.drop_table("pharmacy_inventory")
    op.drop_index("ix_medicines_name", table_name="medicines")
    op.drop_table("medicines")
