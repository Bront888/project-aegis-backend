import re
from datetime import timedelta

import pytest

from app import password_reset
from app.models import PasswordResetCode, User
from app.routers import auth as auth_module
from app.security import hash_password


@pytest.fixture(autouse=True)
def outbox(monkeypatch):
    """Capture emails instead of sending; reset the IP throttle."""
    sent = []
    monkeypatch.setattr(
        password_reset, "send_email", lambda to, subject, text: sent.append((to, text)) or True
    )
    auth_module._hits.clear()
    return sent


@pytest.fixture
def user(db):
    u = User(full_name="Ada", email="ada@example.com", phone_number="0801",
             hashed_password=hash_password("OldPassw0rd"), role="patient")
    db.add(u)
    db.commit()
    return u


def _code(outbox):
    return re.search(r"code is (\d{6})", outbox[-1][1]).group(1)


def _forgot(client, email="ada@example.com"):
    return client.post("/auth/forgot-password", json={"email": email})


def _reset(client, code, password="NewPassw0rd!", email="ada@example.com"):
    return client.post("/auth/reset-password",
                       json={"email": email, "code": code, "new_password": password})


def _login(client, password):
    return client.post("/users/login", json={"email": "ada@example.com", "password": password})


def test_full_reset_flow(client, user, outbox):
    assert _forgot(client).status_code == 200
    assert outbox[-1][0] == "ada@example.com"
    assert _reset(client, _code(outbox)).status_code == 200
    assert _login(client, "NewPassw0rd!").status_code == 200
    assert _login(client, "OldPassw0rd").status_code == 401


def test_unknown_email_gets_same_response_and_no_email(client, outbox):
    known = _forgot(client, "ada@example.com")
    unknown = _forgot(client, "nobody@example.com")
    assert unknown.status_code == 200 and unknown.json() == known.json()
    assert outbox == []


def test_code_is_stored_hashed(client, user, db, outbox):
    _forgot(client)
    record = db.query(PasswordResetCode).one()
    assert _code(outbox) not in record.code_hash


def test_wrong_code_rejected(client, user, outbox):
    _forgot(client)
    wrong = "000000" if _code(outbox) != "000000" else "111111"
    assert _reset(client, wrong).status_code == 400
    assert _login(client, "OldPassw0rd").status_code == 200


def test_code_cannot_be_reused(client, user, outbox):
    _forgot(client)
    code = _code(outbox)
    assert _reset(client, code).status_code == 200
    assert _reset(client, code, "Another1234").status_code == 400


def test_expired_code_rejected(client, user, db, outbox):
    _forgot(client)
    record = db.query(PasswordResetCode).one()
    record.expires_at = record.expires_at - timedelta(hours=1)
    db.commit()
    assert _reset(client, _code(outbox)).status_code == 400


def test_attempt_limit_locks_the_code(client, user, outbox):
    _forgot(client)
    real = _code(outbox)
    wrong = "000000" if real != "000000" else "111111"
    for _ in range(password_reset.MAX_ATTEMPTS):
        assert _reset(client, wrong).status_code == 400
    assert _reset(client, real).status_code == 400  # locked even with the right code


def test_new_request_invalidates_old_code(client, user, outbox):
    _forgot(client)
    first = _code(outbox)
    _forgot(client)
    second = _code(outbox)
    if first != second:
        assert _reset(client, first).status_code == 400
    assert _reset(client, second).status_code == 200


def test_requests_per_hour_limited(client, user, outbox):
    for _ in range(password_reset.MAX_REQUESTS_PER_HOUR + 2):
        assert _forgot(client).status_code == 200
    assert len(outbox) == password_reset.MAX_REQUESTS_PER_HOUR


def test_short_password_rejected(client, user, outbox):
    _forgot(client)
    assert _reset(client, _code(outbox), password="short").status_code == 422


def test_reset_invalidates_existing_refresh_tokens(client, user, outbox):
    refresh = _login(client, "OldPassw0rd").json()["refresh_token"]
    assert client.post("/auth/refresh", json={"refresh_token": refresh}).status_code == 200
    _forgot(client)
    _reset(client, _code(outbox))
    assert client.post("/auth/refresh", json={"refresh_token": refresh}).status_code == 401


def test_ip_throttle(client, monkeypatch):
    monkeypatch.setattr(auth_module, "_MAX_PER_WINDOW", 2)
    assert _forgot(client).status_code == 200
    assert _forgot(client).status_code == 200
    assert _forgot(client).status_code == 429


def test_email_service_disabled_never_logs_code(caplog):
    from app import config, email_service
    config.EMAIL_PROVIDER = "disabled"
    with caplog.at_level("WARNING"):
        assert email_service.send_email("a@b.com", "subj", "code is 123456") is False
    assert "123456" not in caplog.text


def test_resend_adapter_request_shape(monkeypatch):
    import httpx

    from app import config, email_service

    seen = {}

    def fake_post(url, headers, json, timeout):
        seen.update(url=url, auth=headers["Authorization"], body=json)
        return httpx.Response(200, json={"id": "1"})

    monkeypatch.setattr(config, "EMAIL_PROVIDER", "resend")
    monkeypatch.setattr(config, "RESEND_API_KEY", "re_test")
    monkeypatch.setattr(config, "EMAIL_FROM", "OSBRONT <no-reply@mail.osbront.com>")
    monkeypatch.setattr(email_service.httpx, "post", fake_post)

    assert email_service.send_email("a@b.com", "Hi", "body") is True
    assert seen["url"] == "https://api.resend.com/emails"
    assert seen["auth"] == "Bearer re_test"
    assert seen["body"]["to"] == ["a@b.com"] and seen["body"]["from"].startswith("OSBRONT")


def test_resend_failure_does_not_raise(monkeypatch):
    import httpx

    from app import config, email_service

    def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(config, "EMAIL_PROVIDER", "resend")
    monkeypatch.setattr(config, "RESEND_API_KEY", "re_test")
    monkeypatch.setattr(email_service.httpx, "post", boom)
    assert email_service.send_email("a@b.com", "Hi", "body") is False
