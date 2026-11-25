"""GET /prescriptions/order/{id}/document: the order's pharmacist can open the file."""
import pytest

from app.main import app
from app.models import PrescriptionAudit
from app.storage import get_storage
from tests.test_checkout import _checkout, _h, w  # noqa: F401
from tests.test_contracts import FakeStorage

KEY = "docs/" + "a" * 32 + ".png"
PNG = b"\x89PNG\r\n\x1a\nfake"


@pytest.fixture
def rx_order(client, db, w):
    fake = FakeStorage()
    fake.save(KEY, PNG, "image/png")
    app.dependency_overrides[get_storage] = lambda: fake
    oid = _checkout(client, w, items=[{"medicine_id": w["rx"].id, "quantity": 1}]).json()["id"]
    rx = client.post("/prescriptions", headers=_h(w["patient"]),
                     json={"order_id": oid, "document_reference": KEY}).json()
    yield oid, rx["id"]
    app.dependency_overrides.pop(get_storage, None)


def url(oid):
    return f"/prescriptions/order/{oid}/document"


def test_own_pharmacist_patient_and_admin_can_open(client, db, w, rx_order):
    oid, rid = rx_order
    for who in ("ph", "patient", "admin"):
        r = client.get(url(oid), headers=_h(w[who]))
        assert r.status_code == 200 and r.content == PNG and r.headers["content-type"] == "image/png"
        assert r.headers["cache-control"] == "private, no-store"
        assert r.headers["x-content-type-options"] == "nosniff"
        assert "sandbox" in r.headers["content-security-policy"]
    views = db.query(PrescriptionAudit).filter_by(prescription_id=rid, action="viewed").all()
    assert sorted(v.performed_by for v in views) == sorted([w["ph"].id, w["admin"].id])  # patient not logged


def test_others_refused(client, w, rx_order):
    oid, _ = rx_order
    assert client.get(url(oid), headers=_h(w["ph_b"])).status_code == 403   # another pharmacy
    assert client.get(url(oid), headers=_h(w["other"])).status_code == 404  # another patient
    assert client.get(url(oid), headers=_h(w["courier"])).status_code == 403
    assert client.get(url(oid)).status_code == 401


def test_pending_pharmacist_refused(client, db, w, rx_order):
    oid, _ = rx_order
    from app.models import PharmacistProfile
    db.query(PharmacistProfile).filter_by(user_id=w["ph"].id).update({"verification_status": "pending"})
    db.commit()
    assert client.get(url(oid), headers=_h(w["ph"])).status_code == 403


def test_no_prescription_or_bad_reference(client, db, w, rx_order):
    other = _checkout(client, w, items=[{"medicine_id": w["rx"].id, "quantity": 1}]).json()["id"]
    assert client.get(url(other), headers=_h(w["ph"])).status_code == 404
    client.post("/prescriptions", headers=_h(w["patient"]), json={"order_id": other, "document_reference": "typed text"})
    assert client.get(url(other), headers=_h(w["ph"])).status_code == 404


def test_audit_view_keeps_review_working(client, w, rx_order):
    oid, rid = rx_order
    client.get(url(oid), headers=_h(w["ph"]))
    r = client.post(f"/prescriptions/{rid}/review", headers=_h(w["ph"]), json={"status": "approved"})
    assert r.status_code == 200
    body = client.get(f"/orders/{oid}", headers=_h(w["patient"])).json()
    assert body["payment_allowed"] is True
