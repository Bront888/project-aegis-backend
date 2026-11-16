"""pharmacy open/closed toggle with optional auto-close; medicine pack text

Revision ID: n13_open_and_pack
Revises: n12_town_requests
Create Date: 2026-11-16
"""

from alembic import op
import sqlalchemy as sa


revision = "n13_open_and_pack"
down_revision = "n12_town_requests"
branch_labels = None
depends_on = None


def upgrade():
    # Existing pharmacies start open, so nothing changes until a pharmacist uses the toggle.
    op.add_column("pharmacies", sa.Column("open_flag", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("pharmacies", sa.Column("open_until", sa.DateTime(), nullable=True))
    op.add_column("pharmacies", sa.Column("auto_close_time", sa.Time(), nullable=True))
    op.add_column("pharmacies", sa.Column("open_changed_at", sa.DateTime(), nullable=True))
    op.add_column("medicines", sa.Column("pack", sa.String(60), nullable=True))
    op.create_table(
        "pharmacy_open_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("pharmacy_id", sa.Integer(), sa.ForeignKey("pharmacies.id"), nullable=False),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("actor_role", sa.String(20), nullable=False),
        sa.Column("action", sa.String(20), nullable=False),
        sa.Column("auto_close_time", sa.Time(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_pharmacy_open_events_pharmacy_id", "pharmacy_open_events", ["pharmacy_id"])


def downgrade():
    op.drop_index("ix_pharmacy_open_events_pharmacy_id", table_name="pharmacy_open_events")
    op.drop_table("pharmacy_open_events")
    op.drop_column("medicines", "pack")
    for col in ("open_changed_at", "auto_close_time", "open_until", "open_flag"):
        op.drop_column("pharmacies", col)
