"""add courier to orders

Revision ID: ddcefe55d309
Revises: 4f5b63419b28
Create Date: 2026-09-01 10:54:13.987624

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ddcefe55d309'
down_revision: Union[str, Sequence[str], None] = '4f5b63419b28'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("orders", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("courier_id", sa.Integer(), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_orders_courier_id_users",
            "users",
            ["courier_id"],
            ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("orders", schema=None) as batch_op:
        batch_op.drop_constraint(
            "fk_orders_courier_id_users",
            type_="foreignkey",
        )
        batch_op.drop_column("courier_id")
