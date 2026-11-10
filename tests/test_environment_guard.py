import importlib

import pytest

from app.config import validate_environment


@pytest.fixture(autouse=True)
def _restore_config():
    """Tests here reload app.config under other environments; put the test
    settings back afterwards so later tests are not run as production."""
    yield
    import os
    import app.config as cfg
    os.environ["APP_ENV"] = "test"
    os.environ.pop("PAYSTACK_SECRET_KEY", None) if os.environ.get("PAYSTACK_SECRET_KEY", "").startswith("sk_live") else None
    importlib.reload(cfg)


def test_live_key_rejected_outside_production():
    for env in ("staging", "development", "test"):
        with pytest.raises(RuntimeError) as exc:
            validate_environment(env, "sk_live_abcdef123456")
        assert "sk_live_abcdef123456" not in str(exc.value)


def test_live_key_allowed_in_production():
    validate_environment("production", "sk_live_abcdef123456")


def test_test_key_allowed_everywhere():
    for env in ("production", "staging", "development", "test"):
        validate_environment(env, "sk_test_abcdef123456")


def test_missing_key_is_allowed():
    validate_environment("staging", "")


def test_unknown_env_rejected():
    with pytest.raises(RuntimeError):
        validate_environment("prod", "sk_test_x")


def test_app_env_defaults_to_production(monkeypatch):
    import importlib
    import app.config as cfg
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setenv("PAYSTACK_SECRET_KEY", "")
    importlib.reload(cfg)
    assert cfg.APP_ENV == "production"


def test_reload_with_live_key_in_staging_fails(monkeypatch):
    import importlib
    import app.config as cfg
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("PAYSTACK_SECRET_KEY", "sk_live_zzzz")
    with pytest.raises(RuntimeError):
        importlib.reload(cfg)
    monkeypatch.delenv("APP_ENV")
    monkeypatch.setenv("PAYSTACK_SECRET_KEY", "")
    importlib.reload(cfg)
