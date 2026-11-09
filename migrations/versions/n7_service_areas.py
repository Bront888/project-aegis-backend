"""service areas per pharmacy and delivery_town on orders

Revision ID: n7_service_areas
Revises: n6_contracts
Create Date: 2026-11-09
"""

import unicodedata

from alembic import op
import sqlalchemy as sa


revision = "n7_service_areas"
down_revision = "n6_contracts"
branch_labels = None
depends_on = None


def _normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split()).casefold()


def upgrade():
    areas = op.create_table(
        "pharmacy_service_areas",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("pharmacy_id", sa.Integer(), sa.ForeignKey("pharmacies.id"), nullable=False),
        sa.Column("town", sa.String(80), nullable=False),
        sa.Column("display_name", sa.String(80), nullable=False),
        sa.UniqueConstraint("pharmacy_id", "town", name="uq_service_area_pharmacy_town"),
    )
    op.create_index("ix_pharmacy_service_areas_pharmacy_id", "pharmacy_service_areas", ["pharmacy_id"])
    op.create_index("ix_pharmacy_service_areas_town", "pharmacy_service_areas", ["town"])
    op.add_column("orders", sa.Column("delivery_town", sa.String(80), nullable=True))

    # Seed each existing pharmacy with its own city.
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, city FROM pharmacies")).fetchall()
    seed = []
    for pharmacy_id, city in rows:
        display = " ".join((city or "").split())[:80]
        if len(display) >= 2:
            seed.append({"pharmacy_id": pharmacy_id, "town": _normalize(display), "display_name": display})
    if seed:
        op.bulk_insert(areas, seed)


def downgrade():
    op.drop_column("orders", "delivery_town")
    op.drop_index("ix_pharmacy_service_areas_town", table_name="pharmacy_service_areas")
    op.drop_index("ix_pharmacy_service_areas_pharmacy_id", table_name="pharmacy_service_areas")
    op.drop_table("pharmacy_service_areas")
