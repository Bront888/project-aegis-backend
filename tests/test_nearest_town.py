"""GET /locations/nearest-town: nearest active town within ~50 km."""
import logging

import pytest

from app import config
from app.main import _RedactLocationQuery
from tests.test_locations import geo  # noqa: F401

URL = "/locations/nearest-town"


@pytest.fixture
def placed(db, geo):
    # Otukpo, Adoka (about 25 km away) and a hidden town right next to the query point.
    for key, lat, lng in (("otukpo", 7.1906, 8.1300), ("adoka", 7.3833, 8.0167), ("hidden", 7.1950, 8.1320)):
        geo[key].lat, geo[key].lng = lat, lng
    db.commit()
    return geo


def test_nearest_town_shape(client, placed):
    r = client.get(URL, params={"lat": "7.196", "lng": "8.133"})
    assert r.status_code == 200
    g = placed
    assert r.json() == {"id": g["otukpo"].id, "name": "Otukpo",
                        "lga": {"id": g["oturkpo"].id, "name": "Oturkpo"},
                        "state": {"id": g["benue"].id, "name": "Benue"}}  # hidden town skipped
    assert r.headers["cache-control"] == "private, no-store"


def test_picks_the_closer_town(client, placed):
    assert client.get(URL, params={"lat": "7.37", "lng": "8.02"}).json()["name"] == "Adoka"


def test_nothing_within_50km_is_404(client, placed):
    r = client.get(URL, params={"lat": "9.07", "lng": "7.49"})  # Abuja: far from both
    assert r.status_code == 404 and r.json()["detail"] == "No town near you yet"
    # About 60 km due south of Otukpo: still too far.
    assert client.get(URL, params={"lat": "6.65", "lng": "8.13"}).status_code == 404


@pytest.mark.parametrize("lat,lng", [
    ("51.5", "-0.12"), ("3.9", "8.0"), ("14.1", "8.0"), ("7.0", "2.4"), ("7.0", "14.9"),
    ("nan", "8.0"), ("inf", "8.0"), ("abc", "8.0"), ("7.1" + "1" * 30, "8.0"), (None, "8.0"), ("7.0", None),
])
def test_outside_nigeria_or_bad_value_422(client, placed, lat, lng):
    params = {k: v for k, v in (("lat", lat), ("lng", lng)) if v is not None}
    r = client.get(URL, params=params)
    assert r.status_code == 422 and r.json() == {"detail": "Location is outside Nigeria"}
    for v in params.values():
        assert v not in r.text


def test_rate_limited(client, placed, monkeypatch):
    from app.ratelimit import reset
    monkeypatch.setattr(config, "PUBLIC_READS_PER_MINUTE", 2)
    reset()
    for _ in range(2):
        client.get(URL, params={"lat": "7.19", "lng": "8.13"})
    assert client.get(URL, params={"lat": "7.19", "lng": "8.13"}).status_code == 429


def test_open_in_prelaunch(client, placed, monkeypatch):
    monkeypatch.setattr(config, "PRELAUNCH_MODE", True)
    assert client.get(URL, params={"lat": "7.19", "lng": "8.13"}).status_code == 200


def test_coordinates_not_stored(client, placed, db):
    from sqlalchemy import inspect, text
    before = {t: db.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar() for t in inspect(db.bind).get_table_names()}
    client.get(URL, params={"lat": "7.19", "lng": "8.13"})
    after = {t: db.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar() for t in inspect(db.bind).get_table_names()}
    assert before == after


def test_access_log_line_redacted():
    rec = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                            ("1.2.3.4:5", "GET", "/locations/nearest-town?lat=7.19&lng=8.13", "1.1", 200), None)
    _RedactLocationQuery().filter(rec)
    msg = rec.getMessage()
    assert "7.19" not in msg and "8.13" not in msg and "/locations/nearest-town?[redacted]" in msg
    other = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                              ("1.2.3.4:5", "GET", "/locations/states", "1.1", 200), None)
    _RedactLocationQuery().filter(other)
    assert "/locations/states" in other.getMessage()


def test_nothing_logged_by_app(client, placed, caplog):
    caplog.set_level(logging.DEBUG)
    client.get(URL, params={"lat": "7.1906", "lng": "8.1300"})
    server = [r.getMessage() for r in caplog.records if not r.name.startswith("httpx")]  # httpx = the test client
    assert not any("7.1906" in m for m in server)
