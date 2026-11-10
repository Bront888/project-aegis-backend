"""payout accounts (pharmacy subaccounts, courier recipients), history, launch commission

Revision ID: n9_payouts
Revises: n8_locations
Create Date: 2026-11-10
"""

from alembic import op
import sqlalchemy as sa


revision = "n9_payouts"
down_revision = "n8_locations"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("pharmacies", sa.Column("launch_commission_bps", sa.Integer(), nullable=True))
    op.add_column("pharmacies", sa.Column("launch_commission_until", sa.Date(), nullable=True))
    op.create_table(
        "payout_accounts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_type", sa.String(10), nullable=False),
        sa.Column("pharmacy_id", sa.Integer(), sa.ForeignKey("pharmacies.id"), nullable=True),
        sa.Column("courier_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("bank_code", sa.String(20), nullable=False),
        sa.Column("bank_name", sa.String(120), nullable=False),
        sa.Column("account_name", sa.String(200), nullable=False),
        sa.Column("account_last4", sa.String(4), nullable=False),
        sa.Column("account_fingerprint", sa.String(64), nullable=False),
        sa.Column("account_holder", sa.String(10), nullable=False),
        sa.Column("settlement_schedule", sa.String(10), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("paystack_subaccount_code", sa.String(60), nullable=True),
        sa.Column("paystack_recipient_code", sa.String(60), nullable=True),
        sa.Column("pending_account_number_enc", sa.Text(), nullable=True),
        sa.Column("requested_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("decided_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.Column("rejection_reason", sa.String(300), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_payout_accounts_pharmacy_id", "payout_accounts", ["pharmacy_id"])
    op.create_index("ix_payout_accounts_courier_user_id", "payout_accounts", ["courier_user_id"])
    # One active and one pending account per owner, enforced by the database.
    for status in ("active", "pending_approval"):
        op.create_index(f"uq_payout_pharmacy_{status}", "payout_accounts", ["pharmacy_id"], unique=True,
                        postgresql_where=sa.text(f"status = '{status}' AND pharmacy_id IS NOT NULL"),
                        sqlite_where=sa.text(f"status = '{status}' AND pharmacy_id IS NOT NULL"))
        op.create_index(f"uq_payout_courier_{status}", "payout_accounts", ["courier_user_id"], unique=True,
                        postgresql_where=sa.text(f"status = '{status}' AND courier_user_id IS NOT NULL"),
                        sqlite_where=sa.text(f"status = '{status}' AND courier_user_id IS NOT NULL"))
    op.create_table(
        "payout_account_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("payout_account_id", sa.Integer(), sa.ForeignKey("payout_accounts.id"), nullable=False),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("actor_role", sa.String(20), nullable=False),
        sa.Column("action", sa.String(30), nullable=False),
        sa.Column("old_last4", sa.String(4), nullable=True),
        sa.Column("new_last4", sa.String(4), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_payout_account_events_payout_account_id", "payout_account_events", ["payout_account_id"])


def downgrade():
    op.drop_index("ix_payout_account_events_payout_account_id", table_name="payout_account_events")
    op.drop_table("payout_account_events")
    for status in ("active", "pending_approval"):
        op.drop_index(f"uq_payout_courier_{status}", table_name="payout_accounts")
        op.drop_index(f"uq_payout_pharmacy_{status}", table_name="payout_accounts")
    op.drop_index("ix_payout_accounts_courier_user_id", table_name="payout_accounts")
    op.drop_index("ix_payout_accounts_pharmacy_id", table_name="payout_accounts")
    op.drop_table("payout_accounts")
    op.drop_column("pharmacies", "launch_commission_until")
    op.drop_column("pharmacies", "launch_commission_bps")
