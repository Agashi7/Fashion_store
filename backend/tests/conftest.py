import os

# Must be set before any `app.*` module is imported, since
# app.core.config.get_settings() is evaluated at import time in several
# modules (engine creation, etc.).
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("CUSTOMER_JWT_SECRET", "test-customer-secret-please-ignore-32chars")
os.environ.setdefault("STAFF_JWT_SECRET", "test-staff-secret-please-ignore-32characters")
os.environ.setdefault("FIELD_ENCRYPTION_KEY", "test-field-encryption-key-32-chars-min")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/15")
os.environ.setdefault("CELERY_BROKER_URL", "memory://")
os.environ.setdefault("CELERY_RESULT_BACKEND", "cache+memory://")

import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core import redis as redis_module
from app.db import session as session_module
from app.db.base_all import Base


@pytest.fixture()
def db_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)


@pytest.fixture()
def db_session(db_engine, monkeypatch):
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)
    monkeypatch.setattr(session_module, "SessionLocal", TestingSessionLocal)
    session = TestingSessionLocal()
    yield session
    session.close()


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch):
    # `get_redis` is `@lru_cache`-wrapped and every module does
    # `from app.core.redis import get_redis` — patching `redis.from_url`
    # (what it calls internally) and clearing its cache means every caller,
    # regardless of import site, gets the same fake client.
    fake = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(redis_module.redis, "from_url", lambda *a, **k: fake)
    redis_module.get_redis.cache_clear()
    yield fake
    redis_module.get_redis.cache_clear()


@pytest.fixture()
def fake_gateway():
    from tests.fake_gateway import FakePaymentGateway

    return FakePaymentGateway()


@pytest.fixture(autouse=True)
def fake_whatsapp(monkeypatch):
    # Every notification send goes through `app.modules.whatsapp.client`
    # as a module attribute (see app/tasks/notification_tasks.py's own
    # comment on why) specifically so this monkeypatch is observed instead
    # of a real network call to Meta's API firing during tests.
    from app.modules.whatsapp import client as whatsapp_client_module
    from tests.fake_whatsapp import FakeWhatsAppSender

    fake = FakeWhatsAppSender()
    monkeypatch.setattr(whatsapp_client_module, "get_whatsapp_client", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def fake_email(monkeypatch):
    # Same reasoning as fake_whatsapp above: app/tasks/notification_tasks.py
    # looks up `email_client.get_email_client` as a module attribute
    # specifically so this monkeypatch is observed instead of a real SMTP
    # connection attempt firing during tests.
    from app.modules.notifications import client as email_client_module
    from tests.fake_email import FakeEmailSender

    fake = FakeEmailSender()
    monkeypatch.setattr(email_client_module, "get_email_client", lambda: fake)
    return fake


@pytest.fixture()
def client(db_session, fake_gateway):
    from app.main import app

    def _override_get_db():
        yield db_session

    from app.api.deps import get_db
    from app.modules.payments.gateway import get_payment_gateway

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_payment_gateway] = lambda: fake_gateway
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
