"""#8 section 2: waiting list, with the owner's 17 Nov additions."""
import json
import logging

import httpx
import pytest

from app import config, waitlist
from app.models import AdminAuditLog, WaitlistEntry
from tests.test_locations import chain, geo, h, mk_user  # noqa: F401  (geo is a fixture)

URL = "/coverage/waitlist"
PHONE = "0803 123 4567"


def body(g, **kw):
    b = {**chain(g), "consent": True, "contact": "ada@example.com"}
    b.update(kw)
    return b


@pytest.fixture(autouse=True)
def _roomy_limit(monkeypatch):
    monkeypatch.setattr(config, "WAITLIST_PER_HOUR", 100)


@pytest.fixture
def owner(db, geo, monkeypatch):
    o = mk_user(db, "admin", "owner@x.com")
    monkeypatch.setattr(config, "OWNER_ADMIN_EMAILS", frozenset({"owner@x.com"}))
    return o


def test_join_by_town_id_with_contact(client, geo, db):
    r = client.post(URL, json=body(geo, contact=PHONE, role="patient"))
    assert r.status_code == 204 and r.content == b""
    e = db.query(WaitlistEntry).one()
    assert (e.town_id, e.role, e.contact_type) == (geo["otukpo"].id, "patient", "phone")
    assert "803" not in e.contact_enc and e.contact_fp and len(e.contact_fp) == 64  # encrypted, keyed


def test_contact_required(client, geo, db):
    for b in ({**chain(geo)}, {**chain(geo), "consent": True}, body(geo, contact="   ")):
        r = client.post(URL, json=b)
        assert r.status_code == 422 and r.json()["detail"] == waitlist.CONTACT_ERROR
    assert db.query(WaitlistEntry).count() == 0


def test_contact_without_consent_refused_and_not_stored(client, geo, db):
    r = client.post(URL, json=body(geo, contact=PHONE, consent=False))
    assert r.status_code == 422 and r.json()["detail"] == waitlist.CONSENT_ERROR
    assert db.query(WaitlistEntry).count() == 0


@pytest.mark.parametrize("bad", ["12345", "0803123456", "+44 7700 900123", "a@b", "x" * 300 + "@y.com",
                                 "08031234567; DROP TABLE users", "<script>@x.com"])
def test_bad_contact_fixed_text_never_echoed(client, geo, db, bad):
    r = client.post(URL, json=body(geo, contact=bad))
    assert r.status_code in (422, 413)
    assert bad not in r.text and "0803" not in r.text
    assert db.query(WaitlistEntry).count() == 0


def test_type_errors_never_echo_input(client, geo):
    for b in (body(geo, contact=8031234567), body(geo, consent="yes", contact=PHONE),
              body(geo, role="admin", contact=PHONE), body(geo, extra=PHONE), [PHONE], PHONE):
        r = client.post(URL, json=b)
        assert r.status_code == 422 and "803" not in r.text and "input" not in r.text


def test_phone_and_email_normalised_duplicates_ignored(client, geo, db):
    for c in ("08031234567", "+234 803 123 4567", "2348031234567"):
        assert client.post(URL, json=body(geo, contact=c)).status_code == 204
    for c in ("Ada@Example.com", "ada@example.com "):
        assert client.post(URL, json=body(geo, contact=c)).status_code == 204
    assert db.query(WaitlistEntry).count() == 2
    # Same contact in another town is a separate request.
    waitlist.reset_throttle()
    assert client.post(URL, json=body(geo, **chain(geo, "adoka"), contact=PHONE)).status_code == 204
    assert db.query(WaitlistEntry).count() == 3


def test_not_listed_town(client, geo, db):
    b = {"state_id": geo["benue"].id, "lga_id": geo["oturkpo"].id, "town_name": "  Ugbokolo ", "role": "pharmacy",
         "contact": PHONE, "consent": True}
    assert client.post(URL, json=b).status_code == 204
    e = db.query(WaitlistEntry).one()
    assert e.town_id is None and e.typed_town == "Ugbokolo"
    for name, code in (("x", 422), ("Ugbokolo'; DROP TABLE x;--", 422), ("Оtukpo", 422), ("a" * 81, 422)):
        r = client.post(URL, json={**b, "town_name": name})
        assert r.status_code == code and name not in r.text


@pytest.mark.parametrize("override", [
    {"town_id": 999999}, {"lga_id": 999999}, {"state_id": None},
])
def test_chain_rules(client, geo, override):
    r = client.post(URL, json=body(geo, **override))
    assert r.status_code == 422


def test_town_id_and_name_together_refused(client, geo):
    assert client.post(URL, json=body(geo, town_name="Ugbokolo")).status_code == 422


def test_hidden_town_and_wrong_lga_refused(client, geo):
    assert client.post(URL, json=body(geo, **chain(geo, "hidden"))).status_code == 422
    assert client.post(URL, json=body(geo, town_id=geo["ikeja_t"].id)).status_code == 422
    typed = {"state_id": geo["lagos"].id, "lga_id": geo["oturkpo"].id, "town_name": "Ugbokolo", "contact": PHONE,
             "consent": True}
    assert client.post(URL, json=typed).status_code == 422


def test_rate_limit_counts_every_attempt(client, geo, monkeypatch):
    monkeypatch.setattr(config, "WAITLIST_PER_HOUR", 3)
    client.post(URL, json=body(geo, contact="bad"))
    client.post(URL, json=body(geo, contact="bad"))
    client.post(URL, json=body(geo))
    r = client.post(URL, json=body(geo))
    assert r.status_code == 429 and r.headers["retry-after"] == "60"


def test_body_size_bounded(client, geo):
    r = client.post(URL, content=json.dumps({**chain(geo), "bot_token": "x" * 5000}),
                    headers={"content-type": "application/json"})
    assert r.status_code == 413


class _Resp:
    def __init__(self, ok, status=200):
        self.status_code, self._ok = status, ok

    def json(self):
        return {"success": self._ok}


def test_bot_check(client, geo, db, monkeypatch):
    monkeypatch.setattr(config, "TURNSTILE_SECRET_KEY", "secret-x")
    sent = {}

    def fake_post(url, data, timeout):
        sent.update(data)
        return _Resp(data["response"] == "good")
    monkeypatch.setattr(httpx, "post", fake_post)
    assert client.post(URL, json=body(geo, contact=PHONE)).status_code == 400  # no token
    assert client.post(URL, json=body(geo, contact=PHONE, bot_token="bad")).status_code == 400
    assert db.query(WaitlistEntry).count() == 0
    assert client.post(URL, json=body(geo, contact=PHONE, bot_token="good")).status_code == 204
    assert sent["secret"] == "secret-x" and "803" not in json.dumps(sent)  # contact never sent out


def test_bot_check_unreachable_fails_closed(client, geo, db, monkeypatch):
    monkeypatch.setattr(config, "TURNSTILE_SECRET_KEY", "secret-x")

    def boom(*a, **k):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(httpx, "post", boom)
    assert client.post(URL, json=body(geo, bot_token="t")).status_code == 503
    assert db.query(WaitlistEntry).count() == 0


def test_production_without_bot_key_is_closed(client, geo, db, monkeypatch):
    monkeypatch.setattr(config, "APP_ENV", "production")
    monkeypatch.setattr(config, "TURNSTILE_SECRET_KEY", "")
    r = client.post(URL, json=body(geo))
    assert r.status_code == 503 and r.json()["detail"] == waitlist.UNAVAILABLE


def test_contact_never_logged(client, geo, caplog):
    caplog.set_level(logging.DEBUG)
    client.post(URL, json=body(geo, contact=PHONE))
    client.post(URL, json=body(geo, contact="ada@example.com", consent=False))
    assert "803" not in caplog.text and "ada@" not in caplog.text


def test_never_in_public_responses(client, geo):
    client.post(URL, json=body(geo, contact=PHONE))
    for path in ("/coverage/towns", f"/coverage/check?town_id={geo['otukpo'].id}", "/locations/states"):
        assert "803" not in client.get(path).text


def test_demand_counts_per_town_and_role(client, geo, db):
    client.post(URL, json=body(geo, contact=PHONE, role="patient"))
    client.post(URL, json=body(geo, contact="b@example.com", role="patient"))
    client.post(URL, json=body(geo, contact="c@example.com", role="rider"))
    client.post(URL, json={"state_id": geo["benue"].id, "lga_id": geo["oturkpo"].id, "town_name": "Ugbokolo",
                           "contact": PHONE, "consent": True})
    r = client.get("/admin/waitlist/demand", headers=h(geo["admin"]))
    assert r.status_code == 200
    d = r.json()
    assert d["total"] == 4
    top = d["items"][0]
    assert top == {"town_id": geo["otukpo"].id, "town": "Otukpo", "listed": True,
                   "lga": {"id": geo["oturkpo"].id, "name": "Oturkpo"},
                   "state": {"id": geo["benue"].id, "name": "Benue"},
                   "role": "patient", "requests": 2, "with_contact": 2}
    typed = [i for i in d["items"] if not i["listed"]][0]
    assert typed["town"] == "Ugbokolo" and typed["town_id"] is None and typed["role"] is None
    assert "+234" not in r.text and "\"contact\"" not in r.text
    rider = client.get("/admin/waitlist/demand?role=rider", headers=h(geo["admin"])).json()["items"]
    assert [i["requests"] for i in rider] == [1]
    assert len(client.get("/admin/waitlist/demand?role=none", headers=h(geo["admin"])).json()["items"]) == 1


def test_demand_admin_only(client, geo):
    assert client.get("/admin/waitlist/demand").status_code == 401
    assert client.get("/admin/waitlist/demand", headers=h(geo["patient"])).status_code == 403


def test_export_owner_only_and_audited(client, geo, db, owner):
    client.post(URL, json=body(geo, contact=PHONE, role="patient"))
    client.post(URL, json=body(geo, contact="Ada@Example.com", role="rider"))
    client.post(URL, json=body(geo, contact="x@example.com"))  # another town filter below
    assert client.get("/admin/waitlist/export", headers=h(geo["admin"])).status_code == 403
    assert client.get("/admin/waitlist/export", headers=h(geo["patient"])).status_code == 403
    assert db.query(AdminAuditLog).filter_by(action="waitlist.export").count() == 0

    r = client.get(f"/admin/waitlist/export?town_id={geo['otukpo'].id}", headers=h(owner))
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    d = r.json()
    assert d["count"] == 3
    assert {i["contact"] for i in d["items"]} == {"+2348031234567", "ada@example.com", "x@example.com"}
    assert set(d["items"][0]) == {"town", "listed", "lga", "state", "role", "contact_type", "contact", "joined_at"}
    assert client.get("/admin/waitlist/export?role=rider", headers=h(owner)).json()["count"] == 1
    logs = db.query(AdminAuditLog).filter_by(action="waitlist.export").all()
    assert len(logs) == 2 and logs[0].admin_id == owner.id
    assert "803" not in (logs[0].details or "") and "ada" not in (logs[0].details or "")


def test_export_disabled_when_no_owner_set(client, geo, monkeypatch):
    monkeypatch.setattr(config, "OWNER_ADMIN_EMAILS", frozenset())
    assert client.get("/admin/waitlist/export", headers=h(geo["admin"])).status_code == 403


def test_remove_erases_contact_keeps_count(client, geo, db, owner):
    client.post(URL, json=body(geo, contact=PHONE))
    client.post(URL, json=body(geo, **chain(geo, "adoka"), contact=PHONE))
    r = client.post("/admin/waitlist/remove", json={"contact": "+2348031234567"}, headers=h(geo["admin"]))
    assert r.status_code == 200 and r.json() == {"removed": 2}
    assert db.query(WaitlistEntry).count() == 2
    assert db.query(WaitlistEntry).filter(WaitlistEntry.contact_enc.isnot(None)).count() == 0
    log = db.query(AdminAuditLog).filter_by(action="waitlist.remove").one()
    assert "803" not in (log.details or "") + log.summary
    assert client.get("/admin/waitlist/export", headers=h(owner)).json()["count"] == 0
    bad = client.post("/admin/waitlist/remove", json={"contact": "nope"}, headers=h(geo["admin"]))
    assert bad.status_code == 422 and "nope" not in bad.text


def test_retention_purges_old_entries(client, geo, db, monkeypatch):
    from datetime import datetime, timedelta, timezone
    db.add(WaitlistEntry(state_id=geo["benue"].id, lga_id=geo["oturkpo"].id, town_id=geo["otukpo"].id,
                         place_key="t:1", created_at=datetime.now(timezone.utc) - timedelta(days=400)))
    db.commit()
    client.post(URL, json=body(geo))
    assert db.query(WaitlistEntry).count() == 1


def test_production_refuses_test_turnstile_key(monkeypatch):
    import importlib
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "1x0000000000000000000000000000000AA")
    try:
        with pytest.raises(RuntimeError, match="Cloudflare test key"):
            importlib.reload(config)
    finally:
        monkeypatch.undo()
        importlib.reload(config)
