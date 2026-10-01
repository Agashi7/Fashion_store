"""Deployment safeguards; every value here is synthetic, never a live credential."""
import secrets

import pytest
from pydantic import ValidationError
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.exc import OperationalError

from app.core.config import Settings


def production_config(**overrides):
    values = dict(
        ENVIRONMENT="production", DEBUG=False, SQL_ECHO=False,
        CUSTOMER_JWT_SECRET=secrets.token_hex(32), STAFF_JWT_SECRET=secrets.token_hex(32),
        FIELD_ENCRYPTION_KEY=secrets.token_hex(32),
        DATABASE_URL="postgresql+psycopg2://fashion:synthetic@localhost/fashion",
        CORS_ORIGINS=["https://shop.example.com"], REDIS_URL="redis://localhost:6379/0",
        CELERY_BROKER_URL="redis://localhost:6379/1", CELERY_RESULT_BACKEND="redis://localhost:6379/2",
        RAZORPAY_KEY_ID="rzp_live_synthetic", RAZORPAY_KEY_SECRET="synthetic",
        RAZORPAY_WEBHOOK_SECRET="synthetic", WHATSAPP_PHONE_NUMBER_ID="synthetic",
        WHATSAPP_ACCESS_TOKEN="synthetic", WHATSAPP_APP_SECRET="synthetic",
        WHATSAPP_WEBHOOK_VERIFY_TOKEN="synthetic", SMTP_HOST="smtp.example.org",
        SMTP_FROM_ADDRESS="orders@example.org", SMTP_USE_TLS=True,
        CLOUDINARY_CLOUD_NAME="synthetic", CLOUDINARY_API_KEY="synthetic", CLOUDINARY_API_SECRET="synthetic",
    )
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_valid_production_configuration_disables_docs():
    assert production_config().ENABLE_DOCS is False


@pytest.mark.parametrize("overrides", [
    {"DEBUG": True}, {"SQL_ECHO": True}, {"DATABASE_URL": "sqlite:///:memory:"},
    {"DATABASE_URL": "postgresql://postgres:postgres@localhost/fashion"},
    {"CUSTOMER_JWT_SECRET": "changeme-generate-a-real-32-plus-char-secret"},
    {"FIELD_ENCRYPTION_KEY": "x" * 40}, {"CORS_ORIGINS": ["http://shop.example.org"]},
    {"CORS_ORIGINS": ["https://shop.example.org/path"]},
    {"CELERY_BROKER_URL": "memory://"}, {"RAZORPAY_KEY_ID": "rzp_test_synthetic"},
    {"RAZORPAY_WEBHOOK_SECRET": ""}, {"WHATSAPP_APP_SECRET": ""}, {"SMTP_HOST": ""},
    {"SMTP_USE_TLS": False}, {"SMTP_FROM_ADDRESS": "orders@example.com"},
    {"CLOUDINARY_API_SECRET": ""},
])
def test_unsafe_production_configuration_is_rejected(overrides):
    with pytest.raises(ValidationError):
        production_config(**overrides)


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_gateway_url_override_is_refused_in_real_environments(environment):
    overrides = {"ENVIRONMENT": environment, "RAZORPAY_API_BASE_URL": "http://localhost:9999/v1"}
    if environment == "staging":  # production-only checks aside, staging must refuse it too
        overrides["RAZORPAY_KEY_ID"] = "rzp_test_synthetic"
    with pytest.raises(ValidationError):
        production_config(**overrides)


def test_gateway_url_override_is_allowed_locally_for_the_e2e_fake():
    settings = Settings(_env_file=None, ENVIRONMENT="local", RAZORPAY_API_BASE_URL="http://localhost:9999/v1")
    assert settings.RAZORPAY_API_BASE_URL == "http://localhost:9999/v1"


def test_readiness_checks_database_and_redis(client):
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"


def test_readiness_fails_closed_on_redis_outage(client, fake_redis, monkeypatch):
    def offline():
        raise RedisConnectionError("private connection details")
    monkeypatch.setattr(fake_redis, "ping", offline)
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
    assert client.get("/health").status_code == 200


def test_readiness_fails_closed_on_database_outage(client, db_session, monkeypatch):
    def offline(*args, **kwargs):
        raise OperationalError("private connection details", {}, Exception("offline"))
    monkeypatch.setattr(db_session, "execute", offline)
    assert client.get("/ready").status_code == 503


@pytest.mark.parametrize("url", ["file:///etc/passwd", "http://127.0.0.1/", "https://example.com/image.png", "data:text/plain,test"])
def test_invoice_renderer_cannot_fetch_resources(url):
    from app.modules.orders.documents import _deny_resource_fetch
    with pytest.raises(ValueError, match="disabled"):
        _deny_resource_fetch(url)


@pytest.mark.parametrize("claim", ["exp", "sub", "aud", "jti", "token_type"])
def test_tokens_must_contain_every_required_claim(claim):
    import jwt
    from jwt import PyJWTError

    from app.core.config import get_settings
    from app.core.security import TokenAudience, decode_token
    payload = {"exp": 4102444800, "sub": "synthetic", "aud": "customer", "jti": "synthetic", "token_type": "access"}
    del payload[claim]
    token = jwt.encode(payload, get_settings().CUSTOMER_JWT_SECRET, algorithm="HS256")
    with pytest.raises(PyJWTError):
        decode_token(token, audience=TokenAudience.CUSTOMER)
