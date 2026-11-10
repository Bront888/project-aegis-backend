"""Payout accounts (#3 section 4, courier account of section 5) and launch commission."""
import logging
from datetime import date, timedelta

import pytest

from app import config
from app.main import app
from app.models import (
    AdminAuditLog, CourierProfile, Medicine, Order, PayoutAccount, PayoutAccountEvent,
    PharmacistProfile, Pharmacy, PharmacyInventory, User,
)
from app.payouts import provider as provider_mod
from app.payouts import service
from app.payouts.provider import AccountNotFound, Bank, PayoutProviderError, get_payout_provider
from app.security import create_access_token, hash_password

NUM_A = "0123456789"
NUM_B = "9876543210"


class FakePayouts:
    def __init__(self):
        self.calls = []
        self.fail = None
        self.names = {NUM_A: "ADA OBI PHARMACY LTD", NUM_B: "ADA OBI"}

    def list_banks(self):
        if self.fail == "banks":
            raise PayoutProviderError("down")
        return [Bank("044", "Access Bank"), Bank("058", "GTBank")]

    def resolve(self, bank_code, account_number):
        self.calls.append(("resolve", bank_code, account_number))
        if self.fail == "resolve":
            raise PayoutProviderError(f"boom {account_number}")
        if account_number not in self.names:
            raise AccountNotFound("no")
        return self.names[account_number]

    def create_subaccount(self, **kw):
        self.calls.append(("create_subaccount", kw))
        if self.fail == "write":
            raise PayoutProviderError(f"refused {kw['account_number']}")
        return "ACCT_sub_1"

    def update_subaccount(self, code, **kw):
        self.calls.append(("update_subaccount", code, kw))
        if self.fail == "write":
            raise PayoutProviderError(f"refused {kw['account_number']}")

    def create_recipient(self, **kw):
        self.calls.append(("create_recipient", kw))
        if self.fail == "write":
            raise PayoutProviderError("refused")
        return f"RCP_{len(self.calls)}"


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    f = FakePayouts()
    app.dependency_overrides[get_payout_provider] = lambda: f
    provider_mod.reset_bank_cache()
    service.reset_throttle()
    sent = []
    monkeypatch.setattr(service, "send_email", lambda to, subject, text: sent.append((to, subject, text)) or True)
    monkeypatch.setattr(config, "OWNER_ALERT_EMAIL", "owner@example.com")
    f.sent = sent
    yield f
    app.dependency_overrides.pop(get_payout_provider, None)


def h(user):
    return {"Authorization": f"Bearer {create_access_token({'sub': user.email, 'role': user.role})}"}


def mk_user(db, role, email, **kw):
    u = User(full_name=kw.pop("name", "Ada Obi"), email=email, phone_number=email,
             hashed_password=hash_password("x"), role=role, **kw)
    db.add(u)
    db.commit()
    return u


def mk_pharmacist(db, pharmacy, email, status="verified"):
    u = mk_user(db, "pharmacist", email, pharmacy_id=pharmacy.id)
    db.add(PharmacistProfile(
        user_id=u.id, pcn_number=email, license_number=email, license_expiry_date=date(2030, 1, 1),
        professional_document="d", government_id_type="NIN", government_id_number="1",
        government_id_document="d", pharmacy_id=pharmacy.id, professional_position="P",
        emergency_contact_name="e", emergency_contact_relationship="r", emergency_contact_phone="p",
        verification_status=status))
    db.commit()
    return u


def mk_courier(db, email, status="pending"):
    u = mk_user(db, "courier", email, name="Emeka Eze")
    db.add(CourierProfile(
        user_id=u.id, government_id_type="NIN", government_id_number="1", government_id_document="d",
        profile_document="d", vehicle_type="bike", vehicle_registration_number="v",
        driver_license_number=email, driver_license_expiry_date=date(2030, 1, 1),
        driver_license_document="d", delivery_coverage_area="Otukpo", emergency_contact_name="e",
        emergency_contact_relationship="r", emergency_contact_phone="p", verification_status=status))
    db.commit()
    return u


@pytest.fixture
def w(db):
    a = Pharmacy(name="Alpha Pharmacy", city="Otukpo")
    b = Pharmacy(name="Beta Pharmacy", city="Otukpo")
    db.add_all([a, b])
    db.commit()
    return dict(a=a, b=b, ph=mk_pharmacist(db, a, "ph@x.com"), ph_b=mk_pharmacist(db, b, "phb@x.com"),
                pending_ph=mk_pharmacist(db, a, "pend@x.com", status="pending"),
                admin=mk_user(db, "admin", "admin@x.com"), patient=mk_user(db, "patient", "pat@x.com"))


def save(client, user, number=NUM_A, bank="044", **extra):
    return client.put("/pharmacist/payout-account", headers=h(user), json={
        "bank_code": bank, "account_number": number, "account_holder": "business",
        "settlement_schedule": "auto", **extra})


def all_text(db) -> str:
    rows = []
    for model in (PayoutAccount, PayoutAccountEvent, AdminAuditLog):
        for r in db.query(model).all():
            rows.append(repr({c.name: getattr(r, c.name) for c in model.__table__.columns}))
    return "\n".join(rows)


# ---------- banks and lookup ----------

def test_bank_list_access(client, db, w, fake):
    assert client.get("/payouts/banks", headers=h(w["ph"])).json()[0] == {"code": "044", "name": "Access Bank"}
    assert client.get("/payouts/banks", headers=h(mk_courier(db, "c@x.com"))).status_code == 200
    for u in (w["patient"], w["pending_ph"], mk_courier(db, "rej@x.com", status="rejected")):
        assert client.get("/payouts/banks", headers=h(u)).status_code == 403
    assert client.get("/payouts/banks").status_code == 401
    fake.fail = "banks"
    provider_mod.reset_bank_cache()
    assert client.get("/payouts/banks", headers=h(w["ph"])).status_code == 502


def test_resolve_rules(client, w, fake):
    url = "/pharmacist/payout-account/resolve"
    r = client.post(url, headers=h(w["ph"]), json={"bank_code": "044", "account_number": NUM_A})
    assert r.json() == {"account_name": "ADA OBI PHARMACY LTD"}
    assert client.post(url, headers=h(w["ph"]), json={"bank_code": "044", "account_number": "12345"}).status_code == 422
    assert client.post(url, headers=h(w["ph"]), json={"bank_code": "999", "account_number": NUM_A}).status_code == 422
    assert client.post(url, headers=h(w["ph"]), json={"bank_code": "044", "account_number": "1111111111"}).status_code == 404
    assert client.post(url, headers=h(w["pending_ph"]), json={"bank_code": "044", "account_number": NUM_A}).status_code == 403


def test_resolve_is_rate_limited_and_save_counts_too(client, w, monkeypatch):
    monkeypatch.setattr(config, "PAYOUT_RESOLVE_PER_HOUR", 3)
    url = "/pharmacist/payout-account/resolve"
    codes = [client.post(url, headers=h(w["ph"]), json={"bank_code": "044", "account_number": NUM_A}).status_code
             for _ in range(3)]
    assert codes == [200, 200, 200]
    assert save(client, w["ph"]).status_code == 429  # saving looks the name up too
    # another user has their own budget
    assert client.post(url, headers=h(w["ph_b"]), json={"bank_code": "044", "account_number": NUM_A}).status_code == 200


def test_provider_errors_never_echo_the_number(client, w, fake, caplog):
    caplog.set_level(logging.DEBUG)
    fake.fail = "resolve"
    r = client.post("/pharmacist/payout-account/resolve", headers=h(w["ph"]), json={"bank_code": "044", "account_number": NUM_A})
    assert r.status_code == 502 and NUM_A not in r.text
    fake.fail = "write"
    r = save(client, w["ph"])
    assert r.status_code == 502 and NUM_A not in r.text
    assert NUM_A not in caplog.text


# ---------- first account, changes, approval ----------

def test_first_account_is_active_and_masked(client, db, w, fake):
    r = save(client, w["ph"], account_name="SOMEONE ELSE")  # client-sent name is ignored
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "active" and body["account_last4"] == "6789"
    assert body["account_name"] == "ADA OBI PHARMACY LTD" and body["bank_name"] == "Access Bank"
    assert NUM_A not in r.text
    create = [c for c in fake.calls if c[0] == "create_subaccount"][0][1]
    assert create["account_number"] == NUM_A and create["bank_code"] == "044" and create["business_name"] == "Alpha Pharmacy"
    assert NUM_A not in all_text(db)  # never stored for an active account
    assert [e.action for e in db.query(PayoutAccountEvent).all()] == ["created"]
    assert len(fake.sent) == 1 and "6789" in fake.sent[0][2] and NUM_A not in fake.sent[0][2]
    got = client.get("/pharmacist/payout-account", headers=h(w["ph"])).json()
    assert got["account_last4"] == "6789" and got["pending_change"] is None


def test_change_waits_for_admin_then_applies(client, db, w, fake):
    save(client, w["ph"])
    r = save(client, w["ph"], number=NUM_B, bank="058")
    body = r.json()
    assert body["status"] == "active" and body["account_last4"] == "6789"  # payouts stay on the old account
    assert body["pending_change"]["account_last4"] == "3210"
    assert not [c for c in fake.calls if c[0] == "update_subaccount"]
    pending = db.query(PayoutAccount).filter_by(status="pending_approval").one()
    assert pending.pending_account_number_enc and NUM_B not in pending.pending_account_number_enc
    assert "3210" in fake.sent[-1][2] and NUM_B not in fake.sent[-1][2]

    ah = h(w["admin"])
    listed = client.get("/admin/payout-accounts", headers=ah).json()
    assert [(x["account_last4"], x["current_account"]["account_last4"]) for x in listed] == [("3210", "6789")]
    assert NUM_B not in client.get("/admin/payout-accounts", headers=ah).text
    r = client.post(f"/admin/payout-accounts/{pending.id}/approve", headers=ah)
    assert r.status_code == 200 and r.json()["status"] == "active"
    upd = [c for c in fake.calls if c[0] == "update_subaccount"][0]
    assert upd[1] == "ACCT_sub_1" and upd[2]["account_number"] == NUM_B and upd[2]["bank_code"] == "058"
    db.expire_all()
    assert db.query(PayoutAccount).filter_by(status="active").one().account_last4 == "3210"
    assert db.query(PayoutAccount).filter_by(status="superseded").one().account_last4 == "6789"
    assert NUM_B not in all_text(db)  # wiped after approval
    events = [(e.action, e.old_last4, e.new_last4) for e in db.query(PayoutAccountEvent).order_by(PayoutAccountEvent.id)]
    assert events == [("created", None, "6789"), ("change_requested", "6789", "3210"), ("approved", "6789", "3210")]
    audit = db.query(AdminAuditLog).filter_by(action="payout_account.approve").one()
    assert "6789" in audit.details and "3210" in audit.details
    assert client.post(f"/admin/payout-accounts/{pending.id}/approve", headers=ah).status_code == 409


def test_failed_paystack_update_changes_nothing(client, db, w, fake):
    save(client, w["ph"])
    save(client, w["ph"], number=NUM_B)
    pid = db.query(PayoutAccount).filter_by(status="pending_approval").one().id
    fake.fail = "write"
    r = client.post(f"/admin/payout-accounts/{pid}/approve", headers=h(w["admin"]))
    assert r.status_code == 502 and NUM_B not in r.text
    db.expire_all()
    assert db.query(PayoutAccount).filter_by(status="active").one().account_last4 == "6789"
    assert db.get(PayoutAccount, pid).status == "pending_approval"


def test_reject_wipes_the_number(client, db, w, fake):
    save(client, w["ph"])
    save(client, w["ph"], number=NUM_B)
    pid = db.query(PayoutAccount).filter_by(status="pending_approval").one().id
    assert client.post(f"/admin/payout-accounts/{pid}/reject", headers=h(w["admin"]), json={"reason": "x"}).status_code == 422
    r = client.post(f"/admin/payout-accounts/{pid}/reject", headers=h(w["admin"]), json={"reason": "Name does not match"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    db.expire_all()
    assert db.get(PayoutAccount, pid).pending_account_number_enc is None
    assert db.query(AdminAuditLog).filter_by(action="payout_account.reject").count() == 1


def test_same_account_again_is_not_a_change(client, db, w):
    save(client, w["ph"])
    save(client, w["ph"])
    assert db.query(PayoutAccount).count() == 1


def test_only_admin_approves_and_scoping(client, db, w):
    save(client, w["ph"])
    save(client, w["ph"], number=NUM_B)
    pid = db.query(PayoutAccount).filter_by(status="pending_approval").one().id
    for u in (w["ph"], w["patient"]):
        assert client.post(f"/admin/payout-accounts/{pid}/approve", headers=h(u)).status_code == 403
        assert client.get("/admin/payout-accounts", headers=h(u)).status_code == 403
    # pharmacist B cannot see or change pharmacy A's account by any input
    assert client.get("/pharmacist/payout-account", headers=h(w["ph_b"])).status_code == 404
    save(client, w["ph_b"], pharmacy_id=w["a"].id)
    db.expire_all()
    mine = db.query(PayoutAccount).filter_by(pharmacy_id=w["b"].id).all()
    assert len(mine) == 1 and mine[0].status == "active"
    assert db.query(PayoutAccount).filter_by(pharmacy_id=w["a"].id, status="active").one().account_last4 == "6789"


def test_history_is_append_only(client, db, w):
    save(client, w["ph"])
    ev = db.query(PayoutAccountEvent).one()
    ev.new_last4 = "0000"
    with pytest.raises(ValueError):
        db.commit()
    db.rollback()


def test_secret_key_never_returned(client, db, w, monkeypatch):
    monkeypatch.setattr(config, "PAYSTACK_SECRET_KEY", "sk_test_supersecretvalue")
    for r in (save(client, w["ph"]), client.get("/pharmacist/payout-account", headers=h(w["ph"])),
              client.get("/admin/payout-accounts?status=active", headers=h(w["admin"]))):
        assert "sk_test_supersecretvalue" not in r.text


# ---------- courier ----------

def test_courier_account_flow(client, db, w, fake):
    c = mk_courier(db, "rider@x.com")
    url = "/courier/payout-account"
    r = client.put(url, headers=h(c), json={"bank_code": "044", "account_number": NUM_B})
    assert r.status_code == 200 and r.json()["status"] == "active" and r.json()["account_name"] == "ADA OBI"
    assert [k for k, *_ in fake.calls].count("create_recipient") == 1
    r = client.put(url, headers=h(c), json={"bank_code": "058", "account_number": NUM_A})
    assert r.json()["pending_change"]["account_last4"] == "6789"
    pid = db.query(PayoutAccount).filter_by(status="pending_approval", owner_type="courier").one().id
    assert client.post(f"/admin/payout-accounts/{pid}/approve", headers=h(w["admin"])).status_code == 200
    assert [k for k, *_ in fake.calls].count("create_recipient") == 2
    assert client.get(url, headers=h(c)).json()["account_last4"] == "6789"
    assert client.put(url, headers=h(w["ph"]), json={"bank_code": "044", "account_number": NUM_B}).status_code == 403


# ---------- launch rule: no payout account, no orders ----------

def _stocked(db, w):
    med = Medicine(name="Vitamin C", strength="500mg", dosage_form="Tablet", requires_prescription=False)
    db.add(med)
    db.commit()
    for p in (w["a"], w["b"]):
        db.add(PharmacyInventory(pharmacy_id=p.id, medicine_id=med.id, price_kobo=150000, stock_quantity=50,
                                 is_available=True))
    db.commit()
    return med


def test_pharmacy_without_payout_account_is_hidden(client, db, w, monkeypatch):
    med = _stocked(db, w)
    monkeypatch.setattr(config, "REQUIRE_PAYOUT_ACCOUNT", True)
    assert client.get("/catalog/medicines").json()["total"] == 0
    save(client, w["ph"])
    items = client.get("/catalog/medicines").json()["items"]
    assert items[0]["pharmacies_available"] == 1
    offers = client.get(f"/catalog/medicines/{med.id}").json()["offers"]
    assert [o["pharmacy_name"] for o in offers] == ["Alpha Pharmacy"]
    body = {"pharmacy_id": w["b"].id, "delivery_address": "12 Hospital Road, Otukpo",
            "items": [{"medicine_id": med.id, "quantity": 2}]}
    r = client.post("/orders/checkout", headers=h(w["patient"]), json=body)
    assert r.status_code == 409 and r.json()["detail"] == "This pharmacy cannot take orders yet"
    r = client.post("/orders/checkout", headers=h(w["patient"]), json={**body, "pharmacy_id": w["a"].id})
    assert r.status_code == 201


def test_payment_is_split_to_the_subaccount(client, db, w, monkeypatch):
    from app import payment_crud
    from app.payments.providers.base import ProviderResult

    med = _stocked(db, w)
    save(client, w["ph"])
    oid = client.post("/orders/checkout", headers=h(w["patient"]), json={
        "pharmacy_id": w["a"].id, "delivery_address": "12 Hospital Road, Otukpo",
        "items": [{"medicine_id": med.id, "quantity": 2}]}).json()["id"]
    assert client.post(f"/payments/orders/{oid}", headers=h(w["patient"]), json={}).status_code == 201
    seen = []

    class Capture:
        def initialize(self, intent):
            seen.append(intent)
            return ProviderResult(status="pending", provider_reference=intent.reference,
                                  authorization_url="https://checkout.paystack.com/x", access_code="ac")

    result = payment_crud.initialize_payment(db, oid, w["patient"], Capture())
    order = db.get(Order, oid)
    assert seen[0].subaccount_code == "ACCT_sub_1"
    assert seen[0].transaction_charge_kobo == order.total_kobo - order.pharmacy_payout_kobo
    assert seen[0].transaction_charge_kobo == order.service_fee_kobo + order.delivery_fee_kobo + order.commission_kobo
    assert result[0].provider_reference


def test_payment_refused_without_subaccount_when_required(client, db, w, monkeypatch):
    from app import payment_crud

    med = _stocked(db, w)
    oid = client.post("/orders/checkout", headers=h(w["patient"]), json={
        "pharmacy_id": w["a"].id, "delivery_address": "12 Hospital Road, Otukpo",
        "items": [{"medicine_id": med.id, "quantity": 2}]}).json()["id"]
    client.post(f"/payments/orders/{oid}", headers=h(w["patient"]), json={})
    monkeypatch.setattr(config, "REQUIRE_PAYOUT_ACCOUNT", True)
    assert payment_crud.initialize_payment(db, oid, w["patient"], object()) == "pharmacy_not_ready"


def test_production_refuses_payout_flag_off(monkeypatch):
    import importlib
    import app.config as cfg
    try:
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("TOTP_ENCRYPTION_KEY", "kX0D1wC1n2pQ8Q7bqGcI1xM1sT6m9tYp0vV3Kc4bL2Y=")
        monkeypatch.setenv("REQUIRE_PAYOUT_ACCOUNT", "false")
        with pytest.raises(RuntimeError):
            importlib.reload(cfg)
    finally:
        monkeypatch.setenv("APP_ENV", "test")
        monkeypatch.delenv("TOTP_ENCRYPTION_KEY", raising=False)
        monkeypatch.delenv("REQUIRE_PAYOUT_ACCOUNT", raising=False)
        importlib.reload(cfg)


# ---------- commission with a launch rate ----------

def test_launch_commission_applies_until_its_date_and_is_frozen(client, db, w, monkeypatch):
    from app.payouts.service import effective_commission_bps
    med = _stocked(db, w)
    url = f"/admin/pharmacies/{w['a'].id}/commission"
    ah = h(w["admin"])
    today = date.today()
    assert client.put(url, headers=ah, json={"launch_commission_bps": 300}).status_code == 422
    assert client.put(url, headers=ah, json={"commission_rate_bps": 99999}).status_code == 422
    r = client.put(url, headers=ah, json={"commission_rate_bps": 800, "launch_commission_bps": 300,
                                          "launch_commission_until": str(today + timedelta(days=30))})
    assert r.status_code == 200 and r.json()["effective_bps_today"] == 300
    assert client.put(url, headers=h(w["ph"]), json={"commission_rate_bps": 0}).status_code == 403
    oid = client.post("/orders/checkout", headers=h(w["patient"]), json={
        "pharmacy_id": w["a"].id, "delivery_address": "12 Hospital Road, Otukpo",
        "items": [{"medicine_id": med.id, "quantity": 2}]}).json()["id"]
    order = db.get(Order, oid)
    assert order.commission_bps == 300 and order.commission_kobo == 300000 * 300 // 10000
    db.refresh(w["a"])
    assert effective_commission_bps(w["a"], today + timedelta(days=31)) == 800
    client.put(url, headers=ah, json={"commission_rate_bps": 1000})
    db.expire_all()
    assert db.get(Order, oid).commission_bps == 300  # frozen
    assert db.query(AdminAuditLog).filter_by(action="pharmacy.commission.update").count() == 2


def test_offers_are_not_multiplied_by_other_medicines(client, db, w):
    med = _stocked(db, w)
    db.add(Medicine(name="Paracetamol", strength="500mg", dosage_form="Tablet", requires_prescription=False))
    db.commit()
    offers = client.get(f"/catalog/medicines/{med.id}").json()["offers"]
    assert sorted(o["pharmacy_name"] for o in offers) == ["Alpha Pharmacy", "Beta Pharmacy"]
