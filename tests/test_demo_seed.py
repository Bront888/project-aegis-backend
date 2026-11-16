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
