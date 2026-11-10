"""Build ng_states.json and ng_lgas.json from GRID3 boundaries (via geoBoundaries).

Offline, run by a developer, output reviewed and committed. The server only
reads the committed JSON. Needs `shapely` (not a server dependency).

    python scripts/locations/build_admin_areas.py ADM1.geojson ADM2.geojson

Source: geoBoundaries gbOpen NGA ADM1/ADM2 (GRID3, CC BY 4.0).
"""

import json
import sys
from pathlib import Path

from shapely.geometry import shape

from common import STATE_RENAMES, normalise, sha256_file, write_json

OUT = Path(__file__).resolve().parents[2] / "app" / "data" / "locations"


def main(adm1_path: str, adm2_path: str) -> None:
    adm1 = json.load(open(adm1_path, encoding="utf-8"))["features"]
    adm2 = json.load(open(adm2_path, encoding="utf-8"))["features"]

    states = []
    for f in adm1:
        raw = f["properties"]["shapeName"].strip()
        states.append({"name": STATE_RENAMES.get(raw, raw), "geom": shape(f["geometry"])})
    states.sort(key=lambda s: normalise(s["name"]))
    assert len(states) == 37, len(states)
    for i, s in enumerate(states, start=1):
        s["id"] = i

    lgas, problems = [], []
    for f in adm2:
        name = " ".join(f["properties"]["shapeName"].split())
        geom = shape(f["geometry"])
        point = geom.representative_point()
        hits = [s for s in states if s["geom"].contains(point)]
        if len(hits) != 1:
            # Fall back to the state with the largest overlap; record it for review.
            best = max(states, key=lambda s: s["geom"].intersection(geom).area)
            problems.append(f"{name}: point in {len(hits)} states, used overlap -> {best['name']}")
            hits = [best]
        lgas.append({"state_id": hits[0]["id"], "name": name})

    lgas.sort(key=lambda l: (l["state_id"], normalise(l["name"])))
    seen = set()
    for i, l in enumerate(lgas, start=1):
        key = (l["state_id"], normalise(l["name"]))
        assert key not in seen, f"duplicate LGA in state: {l}"
        seen.add(key)
        l["id"] = i
    assert len(lgas) == 774, len(lgas)

    write_json(OUT / "ng_states.json", [{"id": s["id"], "name": s["name"]} for s in states])
    write_json(OUT / "ng_lgas.json", [{"id": l["id"], "state_id": l["state_id"], "name": l["name"]} for l in lgas])
    write_json(OUT / "SOURCES.json", {
        "states_and_lgas": {
            "source": "geoBoundaries gbOpen NGA ADM1/ADM2 (GRID3 Nigeria LGA boundaries, 2022)",
            "licence": "CC BY 4.0",
            "adm1_sha256": sha256_file(adm1_path),
            "adm2_sha256": sha256_file(adm2_path),
            "review_notes": problems,
        }
    })
    print(f"{len(states)} states, {len(lgas)} LGAs, {len(problems)} needing review")
    for p in problems:
        print("  ", p)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
