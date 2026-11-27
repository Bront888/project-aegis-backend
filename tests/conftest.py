import os

# Admin two-step sign-in is covered by its own tests, which switch it on.
os.environ.setdefault("ADMIN_2FA_REQUIRED", "false")
os.environ.setdefault("PARTNER_CONTRACT_REQUIRED", "false")
# Tests run as APP_ENV=test so production-only guards (delivery town) are
# switched on explicitly by the tests that cover them.
os.environ.setdefault("APP_ENV", "test")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.main import app
from app.models import Base
from app.dependencies import get_db


TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "sqlite:///./test_aegis.db")

engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
)

TestingSessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)


@pytest.fixture
def db():
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()

    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client(db):
    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()

@pytest.fixture(autouse=True)
def _reset_public_read_limit():
    from app import ratelimit
    ratelimit.reset()
    yield


@pytest.fixture(autouse=True)
def _reset_town_request_limit():
    from app.routers import locations
    locations.reset_town_request_limit()
    yield


@pytest.fixture(autouse=True)
def _reset_opening_limit():
    from app.routers import opening
    opening.reset_throttle()
    yield


@pytest.fixture(autouse=True)
def _reset_waitlist_limit():
    from app import waitlist
    waitlist.reset_throttle()
    yield
