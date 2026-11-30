"""load the reviewed OpenStreetMap town list (contract update #10) and link
#8 free-text towns only on an exact, unique name match

Revision ID: n11_towns_data
Revises: n10_deliveries
Create Date: 2026-11-11
"""

import json
import unicodedata
from pathlib import Path

from alembic import op
import sqlalchemy as sa


revision = "n11_towns_data"
down_revision = "n10_deliveries"
branch_labels = None
depends_on = None


def _norm(value):
    return " ".join(unicodedata.normalize("NFKC", value).split()).casefold()


def _search(value):
    text = unicodedata.normalize("NFKD", _norm(value))
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


def upgrade():
    op.add_column("towns", sa.Column("search_name", sa.String(80), nullable=True))
    conn = op.get_bind()
    existing = [(town_id, _search(name))
                for town_id, name in conn.execute(sa.text("SELECT id, name FROM towns")).fetchall()]
    if conn.dialect.name == "postgresql":
        # One statement per 1000 towns: a remote database (Supabase) is too
        # slow for one round trip per row inside Render's start-up window.
        for start in range(0, len(existing), 1000):
            chunk = existing[start:start + 1000]
            values = ", ".join(f"(:i{n}, :s{n})" for n in range(len(chunk)))
            params = {}
            for n, (town_id, search) in enumerate(chunk):
                params[f"i{n}"], params[f"s{n}"] = town_id, search
            conn.execute(sa.text(
                f"UPDATE towns AS t SET search_name = v.s FROM (VALUES {values}) AS v(i, s) "
                "WHERE t.id = v.i"), params)
    else:
        for town_id, search in existing:
            conn.execute(sa.text("UPDATE towns SET search_name = :s WHERE id = :i"), {"s": search, "i": town_id})

    data = Path(__file__).resolve().parents[2] / "app" / "data" / "locations"
    towns = json.loads((data / "ng_towns.json").read_text(encoding="utf-8"))
    lgas = json.loads((data / "ng_lgas.json").read_text(encoding="utf-8"))
    have = {r[0] for r in conn.execute(sa.text("SELECT id FROM towns")).fetchall()}
    taken = {(r[0], r[1]) for r in conn.execute(sa.text("SELECT lga_id, normalised_name FROM towns")).fetchall()}
    rows = []
    for t in towns:
        key = (t["lga_id"], _norm(t["name"]))
        if t["id"] in have or key in taken:
            continue  # admin-added towns and earlier rows are never overwritten
        taken.add(key)
        rows.append({"id": t["id"], "lga_id": t["lga_id"], "name": t["name"], "norm": key[1],
                     "search": _search(t["name"]), "lat": t.get("lat"), "lng": t.get("lng")})
    if rows:
        conn.execute(sa.text(
            "INSERT INTO towns (id, lga_id, name, normalised_name, search_name, source, active, lat, lng) "
            "VALUES (:id, :lga_id, :name, :norm, :search, 'osm', :active, :lat, :lng)"),
            [dict(r, active=True) for r in rows])
    if conn.dialect.name == "postgresql":
        op.execute("SELECT setval(pg_get_serial_sequence('towns', 'id'), "
                   "GREATEST((SELECT COALESCE(MAX(id), 0) FROM towns), 1))")

    # Link #8 free-text rows: exact normalised name, exactly one town (in the
    # pharmacy's state when known). Everything else stays in the migration report.
    lga_state = {l["id"]: l["state_id"] for l in lgas}
    all_towns = conn.execute(sa.text("SELECT id, lga_id, normalised_name FROM towns WHERE active")).fetchall()
    by_name = {}
    for tid, lga_id, norm in all_towns:
        by_name.setdefault(norm, []).append((tid, lga_id))

    def pick(text, state_id):
        hits = by_name.get(_norm(text or ""), [])
        if state_id:
            hits = [h for h in hits if lga_state.get(h[1]) == state_id]
        return hits[0] if len(hits) == 1 else None

    pharmacies = {r[0]: r for r in conn.execute(sa.text("SELECT id, city, state_id, town_id FROM pharmacies")).fetchall()}
    for pid, city, state_id, town_id in pharmacies.values():
        if town_id is None:
            hit = pick(city, state_id)
            if hit:
                conn.execute(sa.text("UPDATE pharmacies SET town_id = :t, lga_id = :l, state_id = :s WHERE id = :i"),
                             {"t": hit[0], "l": hit[1], "s": lga_state[hit[1]], "i": pid})
    for area_id, pid, town in conn.execute(sa.text(
            "SELECT id, pharmacy_id, town FROM pharmacy_service_areas WHERE town_id IS NULL")).fetchall():
        state_id = pharmacies.get(pid, (None, None, None, None))[2]
        hit = pick(town, state_id)
        if hit:
            clash = conn.execute(sa.text("SELECT 1 FROM pharmacy_service_areas WHERE pharmacy_id = :p AND town_id = :t"),
                                 {"p": pid, "t": hit[0]}).first()
            if clash is None:
                conn.execute(sa.text("UPDATE pharmacy_service_areas SET town_id = :t, display_name = "
                                     "(SELECT name FROM towns WHERE id = :t) WHERE id = :i"), {"t": hit[0], "i": area_id})


def downgrade():
    # Town rows stay (orders and users may point at them); only the search column goes.
    op.drop_column("towns", "search_name")
