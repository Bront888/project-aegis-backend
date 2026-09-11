"""add professional verification audits

Revision ID: 9b7f3a1c2d4e
Revises: 65a5ac72edd5
Create Date: 2026-09-11 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9b7f3a1c2d4e"
down_revision: Union[str, Sequence[str], None] = "65a5ac72edd5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "professional_verification_audits",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("professional_user_id", sa.Integer(), nullable=False),
        sa.Column("professional_role", sa.String(), nullable=False),
        sa.Column("previous_status", sa.String(), nullable=False),
        sa.Column("new_status", sa.String(), nullable=False),
        sa.Column("performed_by", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("rejection_reason", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(["professional_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["performed_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_professional_verification_audits_id"),
        "professional_verification_audits",
        ["id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_professional_verification_audits_id"),
        table_name="professional_verification_audits",
    )
    op.drop_table("professional_verification_audits")
