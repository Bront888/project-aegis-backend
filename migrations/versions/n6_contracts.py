"""partner contracts and append-only signatures

Revision ID: n6_contracts
Revises: n5_admin_security
Create Date: 2026-11-06
"""

from alembic import op
import sqlalchemy as sa


revision = "n6_contracts"
down_revision = "n5_admin_security"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "contracts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("text_sha256", sa.String(64), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("role", "version", name="uq_contract_role_version"),
    )
    op.create_index(
        "uq_contract_one_active_per_role", "contracts", ["role"], unique=True,
        postgresql_where=sa.text("active"), sqlite_where=sa.text("active = 1"),
    )
    op.create_table(
        "contract_signatures",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("contract_id", sa.Integer(), sa.ForeignKey("contracts.id"), nullable=False),
        sa.Column("text_sha256", sa.String(64), nullable=False),
        sa.Column("signed_name", sa.String(), nullable=False),
        sa.Column("method", sa.String(), nullable=False),
        sa.Column("signed_at", sa.DateTime(), nullable=False),
        sa.Column("ip", sa.String(), nullable=True),
        sa.Column("user_agent", sa.String(), nullable=True),
        sa.Column("document_reference", sa.String(), nullable=True),
        sa.Column("recorded_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.UniqueConstraint("user_id", "contract_id", name="uq_signature_user_contract"),
    )
    op.create_index("ix_contract_signatures_user_id", "contract_signatures", ["user_id"])


def downgrade():
    op.drop_index("ix_contract_signatures_user_id", table_name="contract_signatures")
    op.drop_table("contract_signatures")
    op.drop_index("uq_contract_one_active_per_role", table_name="contracts")
    op.drop_table("contracts")
