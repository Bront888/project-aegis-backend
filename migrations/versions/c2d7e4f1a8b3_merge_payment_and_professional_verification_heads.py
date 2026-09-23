"""merge payment and professional verification heads

Revision ID: c2d7e4f1a8b3
Revises: b1c4d8e9f201, 9b7f3a1c2d4e
Create Date: 2026-09-11 10:30:00.000000

"""
from typing import Sequence, Union


# revision identifiers, used by Alembic.
revision: str = "c2d7e4f1a8b3"
down_revision: Union[str, Sequence[str], None] = ("b1c4d8e9f201", "9b7f3a1c2d4e")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
