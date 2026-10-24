"""add courier earnings and ledger

Revision ID: m5_10_courier_finance
Revises: m3_care_updates
Create Date: 2026-10-08
"""

from alembic import op
import sqlalchemy as sa


revision = "m5_10_courier_finance"
down_revision = "m3_care_updates"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "courier_earning_policies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("amount_kobo", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(), nullable=False, server_default="NGN"),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.execute(
        "INSERT INTO courier_earning_policies "
        "(id, amount_kobo, currency, active, created_at) "
        "VALUES (1, 50000, 'NGN', TRUE, CURRENT_TIMESTAMP)"
    )

    op.create_table(
        "courier_earnings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("courier_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("amount_kobo", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(), nullable=False, server_default="NGN"),
        sa.Column("status", sa.String(), nullable=False, server_default="available"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("order_id", name="uq_courier_earnings_order_id"),
    )

    op.create_table(
        "courier_ledger_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("courier_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("earning_id", sa.Integer(), sa.ForeignKey("courier_earnings.id"), nullable=True),
        sa.Column("entry_type", sa.String(), nullable=False),
        sa.Column("amount_kobo", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(), nullable=False, server_default="NGN"),
        sa.Column("description", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("earning_id", name="uq_courier_ledger_earning_id"),
    )


def downgrade():
    op.drop_table("courier_ledger_entries")
    op.drop_table("courier_earnings")
    op.drop_table("courier_earning_policies")
