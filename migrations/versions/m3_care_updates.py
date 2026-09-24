"""add care updates table

Revision ID: m3_care_updates
Revises:
"""

from alembic import op
import sqlalchemy as sa


revision = "m3_care_updates"
down_revision = "c2d7e4f1a8b3"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "care_updates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("patient_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("message", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["patient_id"], ["users.id"]),
    )
    op.create_index(
        "ix_care_updates_id",
        "care_updates",
        ["id"],
        unique=False,
    )


def downgrade():
    op.drop_index("ix_care_updates_id", table_name="care_updates")
    op.drop_table("care_updates")
