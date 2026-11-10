"""delivery code, failed delivery, courier ledger months and payout entries

Revision ID: n10_deliveries
Revises: n9_payouts
Create Date: 2026-11-10
"""

from alembic import op
import sqlalchemy as sa


revision = "n10_deliveries"
down_revision = "n9_payouts"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("orders", sa.Column("delivery_code_salt", sa.String(32), nullable=True))
    op.add_column("orders", sa.Column("delivery_code_attempts", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("orders", sa.Column("delivery_code_locked", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("orders", sa.Column("delivery_failed_reason", sa.String(20), nullable=True))
    op.add_column("orders", sa.Column("delivery_failed_note", sa.String(300), nullable=True))
    op.add_column("orders", sa.Column("delivery_failed_at", sa.DateTime(), nullable=True))
    op.add_column("courier_ledger_entries", sa.Column("order_id", sa.Integer(), sa.ForeignKey("orders.id"), nullable=True))
    op.add_column("courier_ledger_entries", sa.Column("payout_month", sa.String(7), nullable=True))
    op.add_column("courier_ledger_entries", sa.Column("transfer_reference", sa.String(100), nullable=True))
    op.add_column("courier_ledger_entries", sa.Column("recorded_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True))
    op.create_index("uq_ledger_payout_month", "courier_ledger_entries", ["courier_id", "payout_month"], unique=True,
                    postgresql_where=sa.text("entry_type = 'payout'"), sqlite_where=sa.text("entry_type = 'payout'"))


def downgrade():
    op.drop_index("uq_ledger_payout_month", table_name="courier_ledger_entries")
    for col in ("recorded_by", "transfer_reference", "payout_month", "order_id"):
        op.drop_column("courier_ledger_entries", col)
    for col in ("delivery_failed_at", "delivery_failed_note", "delivery_failed_reason",
                "delivery_code_locked", "delivery_code_attempts", "delivery_code_salt"):
        op.drop_column("orders", col)
