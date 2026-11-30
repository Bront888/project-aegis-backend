"""patient_phone: the assigned rider only, only while the delivery is in progress (30 Nov)."""
from tests.test_deliveries import code_of, h, new_order, w  # noqa: F401


def phone(client, w, order, who):
    r = client.get(f"/orders/{order.id}", headers=h(w[who]))
    return r.status_code, r.json().get("patient_phone")


def test_assigned_rider_sees_phone_while_delivering(client, db, w):
    order = new_order(client, db, w, status="ready_for_delivery", courier=None)
    listed = [o for o in client.get("/orders", headers=h(w["courier"])).json() if o["id"] == order.id]
    assert listed and listed[0].get("patient_phone") is None          # open job: no phone
    client.post(f"/orders/{order.id}/accept", headers=h(w["courier"]))
    assert phone(client, w, order, "courier") == (200, w["patient"].phone_number)
    client.post(f"/orders/{order.id}/start-delivery", headers=h(w["courier"]))
    assert phone(client, w, order, "courier")[1] == w["patient"].phone_number
    mine = [o for o in client.get("/orders", headers=h(w["courier"])).json() if o["id"] == order.id][0]
    assert mine["patient_phone"] == w["patient"].phone_number
    r = client.post(f"/orders/{order.id}/complete-delivery", headers=h(w["courier"]),
                    json={"delivery_code": code_of(order)})
    assert r.status_code == 200 and r.json().get("patient_phone") is None  # gone once delivered
    assert phone(client, w, order, "courier")[1] is None


def test_gone_after_failed_delivery(client, db, w):
    order = new_order(client, db, w)
    assert phone(client, w, order, "courier")[1] == w["patient"].phone_number
    client.post(f"/orders/{order.id}/delivery-failed", headers=h(w["courier"]),
                json={"reason": "no_answer", "called_patient": True})
    assert phone(client, w, order, "courier")[1] is None


def test_nobody_else_gets_it(client, db, w):
    order = new_order(client, db, w)
    assert phone(client, w, order, "other")[0] in (403, 404)
    for who in ("patient", "pharmacist", "admin"):
        code, p = phone(client, w, order, who)
        assert code == 200 and p is None
    other_view = [o for o in client.get("/orders", headers=h(w["other"])).json() if o["id"] == order.id]
    assert all(o.get("patient_phone") is None for o in other_view)
