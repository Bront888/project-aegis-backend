"""waiting list "Tell me when you arrive" (#8 section 2)

Revision ID: n14_waitlist
Revises: n13_open_and_pack
Create Date: 2026-11-17
"""

from alembic import op
import sqlalchemy as sa


revision = "n14_waitlist"
down_revision = "n13_open_and_pack"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "waitlist_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("state_id", sa.Integer(), sa.ForeignKey("states.id"), nullable=False),
        sa.Column("lga_id", sa.Integer(), sa.ForeignKey("lgas.id"), nullable=False),
        sa.Column("town_id", sa.Integer(), sa.ForeignKey("towns.id"), nullable=True),
        sa.Column("typed_town", sa.String(80), nullable=True),
        sa.Column("place_key", sa.String(120), nullable=False),
        sa.Column("role", sa.String(10), nullable=True),
        sa.Column("contact_type", sa.String(5), nullable=True),
        sa.Column("contact_enc", sa.Text(), nullable=True),
        sa.Column("contact_fp", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_waitlist_place", "waitlist_entries", ["place_key"])
    op.create_index("uq_waitlist_place_contact", "waitlist_entries", ["place_key", "contact_fp"],
                    unique=True, postgresql_where=sa.text("contact_fp IS NOT NULL"),
                    sqlite_where=sa.text("contact_fp IS NOT NULL"))


def downgrade():
    op.drop_index("uq_waitlist_place_contact", table_name="waitlist_entries")
    op.drop_index("ix_waitlist_place", table_name="waitlist_entries")
    op.drop_table("waitlist_entries")
