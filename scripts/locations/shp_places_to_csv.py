"""Convert Geofabrik's gis_osm_places_free_1 shapefile to the CSV that
build_towns.py reads (@id,@lat,@lon,name,name:en,place).

Offline only. Needs `pyshp` (not a server dependency).

    python scripts/locations/shp_places_to_csv.py gis_osm_places_free_1.shp places.csv
"""

import csv
import sys

import shapefile

KEEP = {"city", "town", "village", "suburb"}  # suburbs: urban LGAs (Mushin, Ibadan North) have no other places
# Geofabrik tags Abuja as "national_capital"; it is a city.
RENAME = {"national_capital": "city"}


def main(shp_path: str, out_path: str) -> None:
    reader = shapefile.Reader(shp_path, encoding="utf-8")
    fields = [f[0] for f in reader.fields[1:]]
    kept = 0
    with open(out_path, "w", encoding="utf-8", newline="") as fh:
        out = csv.writer(fh)
        out.writerow(["@id", "@lat", "@lon", "name", "name:en", "place"])
        for shape_rec in reader.iterShapeRecords():
            rec = dict(zip(fields, shape_rec.record))
            place = (rec.get("fclass") or "").strip()
            place = RENAME.get(place, place)
            name = (rec.get("name") or "").strip()
            if place not in KEEP or not name or not shape_rec.shape.points:
                continue
            lng, lat = shape_rec.shape.points[0]
            out.writerow([rec.get("osm_id"), lat, lng, name, "", place])
            kept += 1
    print(f"{kept} places written")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
