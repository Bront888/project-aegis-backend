"""Build ng_towns.json from an OpenStreetMap export of Nigerian places.

Offline, run by a developer, output reviewed and committed. The server never
calls a map service. Needs `shapely` (not a server dependency).

    python scripts/locations/build_towns.py places.csv ADM1.geojson ADM2.geojson

`places.csv` is the Overpass CSV export (columns @id,@lat,@lon,name,name:en,place)
of nodes tagged place=city|town|village with a name, inside Nigeria.
Each place is assigned to the LGA polygon that contains it (GRID3 boundaries,
the same source as ng_lgas.json). Places outside every LGA, or with a name
that breaks the town-name rules, are left out and listed in the report.
"""

import csv
import json
import sys
from collections import Counter
from pathlib import Path

from shapely import STRtree
from shapely.geometry import Point, shape

from common import STATE_RENAMES, normalise, sha256_file, write_json

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from app.towns import clean_display_name  # noqa: E402  same rules as admin input

OUT = ROOT / "app" / "data" / "locations"
RANK = {"city": 4, "town": 3, "suburb": 2, "village": 1}
MAX_CSV_BYTES = 200 * 1024 * 1024


def load_lga_polygons(adm1_path, adm2_path, states, lgas):
    """Return [(polygon, lga_id)] using the same state assignment as the LGA file."""
    adm1 = json.load(open(adm1_path, encoding="utf-8"))["features"]
    state_geoms = {}
    for f in adm1:
        raw = f["properties"]["shapeName"].strip()
        state_geoms[normalise(STATE_RENAMES.get(raw, raw))] = shape(f["geometry"])
    state_id_by_name = {normalise(s["name"]): s["id"] for s in states}
    lga_id = {(l["state_id"], normalise(l["name"])): l["id"] for l in lgas}
    out = []
    for f in json.load(open(adm2_path, encoding="utf-8"))["features"]:
        geom = shape(f["geometry"])
        pt = geom.representative_point()
        sid = next(state_id_by_name[n] for n, g in state_geoms.items() if g.contains(pt))
        out.append((geom, lga_id[(sid, normalise(" ".join(f["properties"]["shapeName"].split())))]))
    return out


def main(csv_path, adm1_path, adm2_path):
    if Path(csv_path).stat().st_size > MAX_CSV_BYTES:
        raise SystemExit("CSV larger than expected; refusing")
    states = json.load(open(OUT / "ng_states.json", encoding="utf-8"))
    lgas = json.load(open(OUT / "ng_lgas.json", encoding="utf-8"))
    polys = load_lga_polygons(adm1_path, adm2_path, states, lgas)
    tree = STRtree([p for p, _ in polys])

    skipped = Counter()
    best = {}  # (lga_id, normalised name) -> record
    with open(csv_path, encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        missing = {"@id", "@lat", "@lon", "name", "place"} - set(reader.fieldnames or [])
        if missing:
            raise SystemExit(f"CSV missing columns: {sorted(missing)}")
        for row in reader:
            place = (row.get("place") or "").strip()
            if place not in RANK:
                skipped["other place type"] += 1
                continue
            try:
                lat, lng = float(row["@lat"]), float(row["@lon"])
            except ValueError:
                skipped["bad coordinates"] += 1
                continue
            if not (3.5 <= lat <= 14.5 and 2.5 <= lng <= 15.0):
                skipped["outside Nigeria box"] += 1
                continue
            name = clean_display_name(row.get("name") or "") or clean_display_name(row.get("name:en") or "")
            if name is None:
                skipped["name breaks the rules (script, symbols, length)"] += 1
                continue
            pt = Point(lng, lat)
            hits = [polys[i][1] for i in tree.query(pt) if polys[i][0].contains(pt)]
            if len(hits) != 1:
                skipped["not inside exactly one LGA"] += 1
                continue
            key = (hits[0], normalise(name))
            rec = {"lga_id": hits[0], "name": name, "lat": round(lat, 5), "lng": round(lng, 5),
                   "place": place, "osm_node": int(row["@id"])}
            old = best.get(key)
            if old is not None:
                skipped["duplicate name in the same LGA (kept the larger place)"] += 1
                if RANK[place] <= RANK[old["place"]]:
                    continue
            best[key] = rec

    towns = sorted(best.values(), key=lambda t: (t["lga_id"], normalise(t["name"])))
    for i, t in enumerate(towns, start=1):
        t["id"] = i
    write_json(OUT / "ng_towns.json", [
        {"id": t["id"], "lga_id": t["lga_id"], "name": t["name"], "lat": t["lat"], "lng": t["lng"]}
        for t in towns])

    per_lga = Counter(t["lga_id"] for t in towns)
    empty = [l for l in lgas if per_lga[l["id"]] == 0]
    sources = json.load(open(OUT / "SOURCES.json", encoding="utf-8"))
    sources["towns"] = {
        "source": "OpenStreetMap contributors, Overpass export of place=city|town|village nodes in Nigeria",
        "licence": "ODbL 1.0 (credit: (c) OpenStreetMap contributors)",
        "csv_sha256": sha256_file(csv_path),
        "towns": len(towns),
        "by_place": dict(Counter(t["place"] for t in towns)),
        "skipped": dict(skipped),
        "lgas_without_towns": [f"{l['name']} ({l['state_id']})" for l in empty],
    }
    write_json(OUT / "SOURCES.json", sources)
    print(f"{len(towns)} towns; skipped {sum(skipped.values())}: {dict(skipped)}")
    print(f"{len(empty)} LGAs without any town")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
