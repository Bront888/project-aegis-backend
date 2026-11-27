"""GET /admin/orders/{id} lists the medicines of a checkout order (25 Nov)."""
from tests.test_checkout import _checkout, _h, _mark_paid, w  # noqa: F401


def test_admin_detail_has_items_and_paid(client, db, w):
    oid = _checkout(client, w).json()["id"]
    d = client.get(f"/admin/orders/{oid}", headers=_h(w["admin"])).json()
    assert d["paid"] is False
    assert d["items"] and {"medicine_id", "medicine_name", "unit_price_kobo", "quantity"} == set(d["items"][0])
    assert sum(i["unit_price_kobo"] * i["quantity"] for i in d["items"]) == d["subtotal_kobo"]
    _mark_paid(db, oid, w["patient"])
    d = client.get(f"/admin/orders/{oid}", headers=_h(w["admin"])).json()
    assert d["paid"] is True and d["payment_status"] == "successful"


def test_legacy_order_shape_unchanged(client, db, w):
    from app.models import Order
    legacy = Order(patient_id=w["patient"].id, pharmacy_id=w["a"].id, medicine_name="Typed", quantity=1, status="pending")
    db.add(legacy)
    db.commit()
    d = client.get(f"/admin/orders/{legacy.id}", headers=_h(w["admin"])).json()
    assert "items" not in d and "paid" not in d and "total_kobo" not in d
