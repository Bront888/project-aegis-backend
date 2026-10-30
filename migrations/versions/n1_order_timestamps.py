"""add created_at and updated_at to orders

Revision ID: n1_order_timestamps
Revises: m5_10_courier_finance
Create Date: 2026-10-29
"""

from alembic import op
import sqlalchemy as sa


revision = "n1_order_timestamps"
down_revision = "m5_10_courier_finance"
branch_labels = None
depends_on = None


def upgrade():
    # Added nullable first so existing rows can be backfilled; SQLite cannot
    # add a NOT NULL column with a non-constant default.
    op.add_column("orders", sa.Column("created_at", sa.DateTime(), nullable=True))
    op.add_column("orders", sa.Column("updated_at", sa.DateTime(), nullable=True))
    op.execute(
        "UPDATE orders SET created_at = CURRENT_TIMESTAMP, "
        "updated_at = CURRENT_TIMESTAMP WHERE created_at IS NULL"
    )
    with op.batch_alter_table("orders") as batch:
        batch.alter_column("created_at", existing_type=sa.DateTime(), nullable=False)
    op.create_index("ix_orders_created_at", "orders", ["created_at"])


def downgrade():
    op.drop_index("ix_orders_created_at", table_name="orders")
    with op.batch_alter_table("orders") as batch:
        batch.drop_column("updated_at")
        batch.drop_column("created_at")
