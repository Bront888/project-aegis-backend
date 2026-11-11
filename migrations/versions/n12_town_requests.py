"""town requests ("My town isn't listed", #10 section 4)

Revision ID: n12_town_requests
Revises: n11_towns_data
Create Date: 2026-11-11
"""

from alembic import op
import sqlalchemy as sa


revision = "n12_town_requests"
down_revision = "n11_towns_data"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "town_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("lga_id", sa.Integer(), sa.ForeignKey("lgas.id"), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("town_id", sa.Integer(), sa.ForeignKey("towns.id"), nullable=True),
        sa.Column("resolved_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_town_requests_user_id", "town_requests", ["user_id"])


def downgrade():
    op.drop_index("ix_town_requests_user_id", table_name="town_requests")
    op.drop_table("town_requests")
