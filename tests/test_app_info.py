import pytest

from app import config
from app.ratelimit import reset


def test_min_version_public_and_cached(client):
    r = client.get("/app/min-version")
    assert r.status_code == 200
    assert r.json() == {"android": "1.0.0", "ios": "1.0.0"}
    assert r.headers["cache-control"] == "public, max-age=300"


def test_min_version_reads_config(client, monkeypatch):
    monkeypatch.setattr(config, "MIN_APP_VERSION_ANDROID", "1.4.2")
    monkeypatch.setattr(config, "MIN_APP_VERSION_IOS", "2.0.0")
    assert client.get("/app/min-version").json() == {"android": "1.4.2", "ios": "2.0.0"}


def test_min_version_rate_limited(client, monkeypatch):
    monkeypatch.setattr(config, "PUBLIC_READS_PER_MINUTE", 2)
    reset()
    assert client.get("/app/min-version").status_code == 200
    assert client.get("/app/min-version").status_code == 200
    r = client.get("/app/min-version")
    assert r.status_code == 429
    assert r.headers["retry-after"] == "60"


@pytest.mark.parametrize("bad", ["1.0", "v1.0.0", "1.0.0-beta", "1..0", "01.0.0", "1.0", "abc", ""])
def test_bad_values_rejected(monkeypatch, bad):
    monkeypatch.setenv("MIN_APP_VERSION_ANDROID", bad)
    with pytest.raises(RuntimeError):
        config._min_version("MIN_APP_VERSION_ANDROID")


@pytest.mark.parametrize("good", ["1.0.0", "0.9.12", "10.20.300"])
def test_good_values_accepted(monkeypatch, good):
    monkeypatch.setenv("MIN_APP_VERSION_IOS", good)
    assert config._min_version("MIN_APP_VERSION_IOS") == good
