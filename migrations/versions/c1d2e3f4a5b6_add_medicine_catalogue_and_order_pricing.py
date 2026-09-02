"""add medicine catalogue and order pricing

Revision ID: c1d2e3f4a5b6
Revises: faf477194f61
"""

from alembic import op
import sqlalchemy as sa


revision = "c1d2e3f4a5b6"
down_revision = "faf477194f61"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "medicines",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("unit_price_kobo", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )

    op.add_column("orders", sa.Column("medicine_id", sa.Integer(), nullable=True))
    op.add_column("orders", sa.Column("unit_price_kobo", sa.Integer(), nullable=True))
    op.add_column("orders", sa.Column("total_amount_kobo", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_orders_medicine_id_medicines",
        "orders",
        "medicines",
        ["medicine_id"],
        ["id"],
    )


def downgrade():
    op.drop_constraint("fk_orders_medicine_id_medicines", "orders", type_="foreignkey")
    op.drop_column("orders", "total_amount_kobo")
    op.drop_column("orders", "unit_price_kobo")
    op.drop_column("orders", "medicine_id")
    op.drop_table("medicines")
