import pytest
from sqlalchemy.orm import sessionmaker

from app import config, demo_seed
from app.locations import load_reference_data
from app.models import Lga, Pharmacy, PharmacyInventory, Town, User
from app.towns import normalize_town


def test_refuses_production(monkeypatch):
    monkeypatch.setattr(config, "APP_ENV", "production")
    with pytest.raises(SystemExit):
        demo_seed.seed()


def test_seed_is_idempotent_and_needs_a_password(db, monkeypatch):
    load_reference_data(db, include_towns=False)
    lga = db.query(Lga).filter_by(name="Oturkpo").one()
    db.add(Town(lga_id=lga.id, name="Otukpo", normalised_name=normalize_town("Otukpo"), search_name="otukpo"))
    db.commit()
    monkeypatch.setattr(demo_seed, "SessionLocal", sessionmaker(bind=db.get_bind()))
    monkeypatch.setenv("DEMO_PASSWORD", "short")
    demo_seed.seed()
    assert db.query(Pharmacy).count() == 0
    monkeypatch.setenv("DEMO_PASSWORD", "a-long-demo-password")
    demo_seed.seed()
    demo_seed.seed()
    db.expire_all()
    assert db.query(Pharmacy).filter_by(name=demo_seed.PHARMACY).count() == 1
    assert db.query(PharmacyInventory).count() == len(demo_seed.MEDICINES)
    assert {u.email for u in db.query(User).all()} == {a[1] for a in demo_seed.ACCOUNTS}


def test_paystack_return_page_comes_from_server_config(monkeypatch):
    from app.payments.providers import paystack
    from app.payments.providers.base import PaymentIntent

    sent = {}

    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"status": True, "data": {"reference": "R1", "authorization_url": "https://checkout.paystack.com/x",
                                             "access_code": "ac"}}

    class FakeClient:
        def post(self, url, headers=None, json=None, **kw):
            sent.update(json)
            return FakeResponse()

    provider = paystack.PaystackProvider(client=FakeClient())
    monkeypatch.setattr(config, "PAYSTACK_CALLBACK_URL", "https://osbront.example/payment/return")
    provider.initialize(PaymentIntent(amount_kobo=100, currency="NGN", customer_email="a@b.c", reference="R1"))
    assert sent["callback_url"] == "https://osbront.example/payment/return"
    monkeypatch.setattr(config, "PAYSTACK_CALLBACK_URL", "")
    sent.clear()
    provider.initialize(PaymentIntent(amount_kobo=100, currency="NGN", customer_email="a@b.c", reference="R1"))
    assert "callback_url" not in sent


def test_seed_makes_demo_dispatch_and_payout_data(db, monkeypatch):
    from app.models import CourierLedgerEntry, Order, Payment
    load_reference_data(db, include_towns=False)
    lga = db.query(Lga).filter_by(name="Oturkpo").one()
    db.add(Town(lga_id=lga.id, name="Otukpo", normalised_name=normalize_town("Otukpo"), search_name="otukpo"))
    db.commit()
    monkeypatch.setattr(demo_seed, "SessionLocal", sessionmaker(bind=db.get_bind()))
    monkeypatch.setenv("DEMO_PASSWORD", "a-long-demo-password")
    demo_seed.seed()
    demo_seed.seed()  # idempotent
    db.expire_all()
    rider = db.query(User).filter_by(email="demo.rider@osbront.test").one()
    orders = db.query(Order).order_by(Order.id).all()
    assert [o.status for o in orders] == ["ready_for_delivery", "delivered"]
    assert all(o.courier_id == rider.id and o.delivery_town == "Otukpo" for o in orders)
    assert all("not a real address" in o.delivery_address for o in orders)
    pays = db.query(Payment).order_by(Payment.order_id).all()
    assert [(p.status, p.provider) for p in pays] == [("successful", "demo")] * 2
    assert [p.amount_kobo for p in pays] == [o.total_kobo for o in orders]
    ledger = db.query(CourierLedgerEntry).filter_by(courier_id=rider.id).all()
    assert len(ledger) == 1 and ledger[0].entry_type == "earning" and ledger[0].order_id == orders[1].id
    assert ledger[0].amount_kobo == orders[1].courier_payout_kobo
    # stock was reserved like a real checkout
    para = next(m for m in demo_seed.MEDICINES if m[0] == "Paracetamol")
    from app.models import Medicine
    inv = (db.query(PharmacyInventory).join(Medicine, Medicine.id == PharmacyInventory.medicine_id)
           .filter(Medicine.name == "Paracetamol").one())
    assert inv.stock_quantity == para[7] - 2
