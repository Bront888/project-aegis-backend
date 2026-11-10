"""states, LGAs and towns (contract update #10); town ids on users, pharmacies,
service areas and orders. Loads the committed data files and links existing
rows only on an exact, unique name match (never a guess).

Revision ID: n8_locations
Revises: n7_service_areas
Create Date: 2026-11-09
"""

from alembic import op
import sqlalchemy as sa


revision = "n8_locations"
down_revision = "n7_service_areas"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "states",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(60), nullable=False, unique=True),
    )
    op.create_table(
        "lgas",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("state_id", sa.Integer(), sa.ForeignKey("states.id"), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.UniqueConstraint("state_id", "name", name="uq_lga_state_name"),
    )
    op.create_index("ix_lgas_state_id", "lgas", ["state_id"])
    op.create_table(
        "towns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("lga_id", sa.Integer(), sa.ForeignKey("lgas.id"), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("normalised_name", sa.String(80), nullable=False),
        sa.Column("source", sa.String(10), nullable=False, server_default="osm"),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("lat", sa.Float(), nullable=True),
        sa.Column("lng", sa.Float(), nullable=True),
        sa.UniqueConstraint("lga_id", "normalised_name", name="uq_town_lga_name"),
    )
    op.create_index("ix_towns_lga_id", "towns", ["lga_id"])
    op.create_index("ix_towns_normalised_name", "towns", ["normalised_name"])

    for table in ("users", "pharmacies"):
        op.add_column(table, sa.Column("state_id", sa.Integer(), sa.ForeignKey("states.id"), nullable=True))
        op.add_column(table, sa.Column("lga_id", sa.Integer(), sa.ForeignKey("lgas.id"), nullable=True))
        op.add_column(table, sa.Column("town_id", sa.Integer(), sa.ForeignKey("towns.id"), nullable=True))
    op.add_column("pharmacies", sa.Column("street_address", sa.String(300), nullable=True))
    op.add_column("pharmacy_service_areas", sa.Column("town_id", sa.Integer(), sa.ForeignKey("towns.id"), nullable=True))
    op.create_index("ix_pharmacy_service_areas_town_id", "pharmacy_service_areas", ["town_id"])
    op.add_column("orders", sa.Column("delivery_town_id", sa.Integer(), sa.ForeignKey("towns.id"), nullable=True))

    # Plain SQL only: ORM models change in later migrations.
    import json
    import unicodedata
    from pathlib import Path

    def norm(value):
        return " ".join(unicodedata.normalize("NFKC", value).split()).casefold()

    data = Path(__file__).resolve().parents[2] / "app" / "data" / "locations"

    def read(name):
        path = data / name
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []

    conn = op.get_bind()
    states = read("ng_states.json")
    lgas = read("ng_lgas.json")
    towns = read("ng_towns.json")
    if states:
        conn.execute(sa.text("INSERT INTO states (id, name) VALUES (:id, :name)"), states)
    if lgas:
        conn.execute(sa.text("INSERT INTO lgas (id, state_id, name) VALUES (:id, :state_id, :name)"), lgas)
    if towns:
        conn.execute(sa.text(
            "INSERT INTO towns (id, lga_id, name, normalised_name, source, active, lat, lng) "
            "VALUES (:id, :lga_id, :name, :norm, 'osm', :active, :lat, :lng)"),
            [dict(t, norm=norm(t["name"]), active=True) for t in towns])

    # Link existing rows only on an exact, unique, normalised name match.
    by_name = {}
    for t in towns:
        by_name.setdefault(norm(t["name"]), []).append(t)
    lga_state = {l["id"]: l["state_id"] for l in lgas}
    for area_id, pharmacy_id, town in conn.execute(sa.text(
            "SELECT id, pharmacy_id, town FROM pharmacy_service_areas")).fetchall():
        hits = by_name.get(town, [])
        if len(hits) == 1:
            conn.execute(sa.text("UPDATE pharmacy_service_areas SET town_id = :t WHERE id = :i"),
                         {"t": hits[0]["id"], "i": area_id})
    for pharmacy_id, city in conn.execute(sa.text("SELECT id, city FROM pharmacies")).fetchall():
        hits = by_name.get(norm(city or ""), [])
        if len(hits) == 1:
            t = hits[0]
            conn.execute(sa.text(
                "UPDATE pharmacies SET town_id = :t, lga_id = :l, state_id = :s WHERE id = :i"),
                {"t": t["id"], "l": t["lga_id"], "s": lga_state[t["lga_id"]], "i": pharmacy_id})
    # Whatever is left is listed in GET /admin/locations/migration-report.

    # Postgres sequences must start after the fixed ids from the data files.
    if op.get_bind().dialect.name == "postgresql":
        for table in ("states", "lgas", "towns"):
            op.execute(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                       f"GREATEST((SELECT COALESCE(MAX(id), 0) FROM {table}), 1))")


def downgrade():
    op.drop_column("orders", "delivery_town_id")
    op.drop_index("ix_pharmacy_service_areas_town_id", table_name="pharmacy_service_areas")
    op.drop_column("pharmacy_service_areas", "town_id")
    op.drop_column("pharmacies", "street_address")
    for table in ("pharmacies", "users"):
        op.drop_column(table, "town_id")
        op.drop_column(table, "lga_id")
        op.drop_column(table, "state_id")
    op.drop_index("ix_towns_normalised_name", table_name="towns")
    op.drop_index("ix_towns_lga_id", table_name="towns")
    op.drop_table("towns")
    op.drop_index("ix_lgas_state_id", table_name="lgas")
    op.drop_table("lgas")
    op.drop_table("states")
