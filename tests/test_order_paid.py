"""`paid` on orders: patient, the order's pharmacy and admins; never couriers."""
from tests.test_checkout import _checkout, _h, _mark_paid, w  # noqa: F401


def test_paid_flag_visibility(client, db, w):
    oid = _checkout(client, w).json()["id"]
    assert client.get(f"/orders/{oid}", headers=_h(w["ph"])).json()["paid"] is False
    _mark_paid(db, oid, w["patient"])
    for who in ("patient", "ph", "admin"):
        assert client.get(f"/orders/{oid}", headers=_h(w[who])).json()["paid"] is True
    listed = [o for o in client.get("/orders", headers=_h(w["ph"])).json() if o["id"] == oid][0]
    assert listed["paid"] is True
    courier_view = [o for o in client.get("/orders", headers=_h(w["courier"])).json() if o["id"] == oid]
    assert all(o.get("paid") is None for o in courier_view)
