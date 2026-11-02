"""checkout: order items, frozen order amounts, pharmacy commission rate

Revision ID: n4_checkout
Revises: n3_catalog
Create Date: 2026-11-02
"""

from alembic import op
import sqlalchemy as sa


revision = "n4_checkout"
down_revision = "n3_catalog"
branch_labels = None
depends_on = None

ORDER_COLUMNS = [
    ("delivery_address", sa.String()),
    ("subtotal_kobo", sa.Integer()),
    ("service_fee_kobo", sa.Integer()),
    ("delivery_fee_kobo", sa.Integer()),
    ("total_kobo", sa.Integer()),
    ("commission_bps", sa.Integer()),
    ("commission_kobo", sa.Integer()),
    ("pharmacy_payout_kobo", sa.Integer()),
    ("courier_payout_kobo", sa.Integer()),
]


def upgrade():
    with op.batch_alter_table("orders") as batch:
        for name, kind in ORDER_COLUMNS:
            batch.add_column(sa.Column(name, kind, nullable=True))
        batch.add_column(
            sa.Column("stock_reserved", sa.Boolean(), nullable=False, server_default=sa.false())
        )
    with op.batch_alter_table("pharmacies") as batch:
        batch.add_column(sa.Column("commission_rate_bps", sa.Integer(), nullable=True))

    op.create_table(
        "order_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("medicine_id", sa.Integer(), sa.ForeignKey("medicines.id"), nullable=False),
        sa.Column("medicine_name", sa.String(), nullable=False),
        sa.Column("requires_prescription", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("unit_price_kobo", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.UniqueConstraint("order_id", "medicine_id", name="uq_order_item_medicine"),
        sa.CheckConstraint("quantity > 0", name="ck_order_item_quantity_positive"),
        sa.CheckConstraint("unit_price_kobo > 0", name="ck_order_item_price_positive"),
    )
    op.create_index("ix_order_items_order_id", "order_items", ["order_id"])


def downgrade():
    op.drop_index("ix_order_items_order_id", table_name="order_items")
    op.drop_table("order_items")
    with op.batch_alter_table("pharmacies") as batch:
        batch.drop_column("commission_rate_bps")
    with op.batch_alter_table("orders") as batch:
        batch.drop_column("stock_reserved")
        for name, _ in reversed(ORDER_COLUMNS):
            batch.drop_column(name)
