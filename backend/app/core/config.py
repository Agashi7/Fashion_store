"""Application configuration.

All configuration is sourced from environment variables via pydantic-settings.
No secret may ever be hardcoded here or anywhere else in the codebase — see
`.env.example` for the full contract of what must be set in each environment
(local / staging / production).

Ref: Master Development Plan WP01-T02; Reconciled Spec §Technical Architecture.
"""
from functools import lru_cache
from typing import Literal

from pydantic import AnyHttpUrl, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Environment ---
    ENVIRONMENT: Literal["local", "staging", "production", "test"] = "local"
    DEBUG: bool = False

    # --- App ---
    PROJECT_NAME: str = "Fashion Store API"
    API_V1_PREFIX: str = "/api/v1"
    ENABLE_DOCS: bool = True  # must be False in production (Master Plan §9)

    # --- Security / JWT ---
    # Two separate signing secrets so a customer token can never be replayed
    # as a staff token or vice versa (RBAC-4).
    CUSTOMER_JWT_SECRET: str = Field(..., min_length=32)
    STAFF_JWT_SECRET: str = Field(..., min_length=32)
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # --- Database ---
    # Production target is PostgreSQL (see DECISIONS.md D-DB1 — switched
    # from the Reconciled Spec's SQL Server to avoid SQL Server's paid
    # licensing tiers on a single-VPS, single-shop deployment). Tests
    # override with a SQLite URL — see tests/conftest.py.
    DATABASE_URL: str = Field(
        default="postgresql+psycopg2://postgres:postgres@localhost:5432/fashion_store"
    )
    DB_POOL_SIZE: int = 10
    DB_POOL_MAX_OVERFLOW: int = 20
    SQL_ECHO: bool = False

    # --- Redis / Celery ---
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"

    # --- OTP ---
    OTP_LENGTH: int = 6
    OTP_EXPIRE_SECONDS: int = 300
    OTP_MAX_PER_PHONE_PER_WINDOW: int = 3
    # F70 — how long an unpaid PREPAID_FULL/COD_TOKEN_ADVANCE order holds
    # its stock deduction at PLACED before orders/tasks::expire_stale_
    # orders auto-cancels it and releases the stock back for sale.
    ORDER_PAYMENT_TIMEOUT_MINUTES: int = 30
    OTP_RATE_LIMIT_WINDOW_SECONDS: int = 600  # 10 minutes

    # --- Email/password login throttling ---
    # A pentest pass found POST /customers/login had no throttle at all
    # (unlike the OTP path's 3-per-10-min + 5-attempts-per-code limits) —
    # unlimited password guesses against any known email. Same window
    # shape as OTP's own rate limit, applied per-email.
    LOGIN_MAX_ATTEMPTS_PER_WINDOW: int = 5
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = 600  # 10 minutes
    REGISTER_MAX_PER_IP_PER_WINDOW: int = 10
    # Longer-horizon cap on *wrong* OTP submissions per phone, on top of the
    # per-code attempt limit: each fresh code otherwise re-arms 5 more guesses.
    OTP_MAX_FAILED_VERIFY_PER_WINDOW: int = 10
    OTP_VERIFY_FAIL_WINDOW_SECONDS: int = 3600
    REGISTER_RATE_LIMIT_WINDOW_SECONDS: int = 3600

    # --- Wishlist alerts (Module 1.8) ---
    # A pentest pass found each 0->positive stock transition or price
    # decrease fired a fresh WhatsApp alert with zero suppression — a
    # staff member toggling a price down/up/down (testing values, a
    # correction) re-spammed every opted-in shopper on every toggle. A
    # Redis TTL cooldown, not a DB column: the schema deliberately has
    # no "already notified" tracking (see wishlist/service.py's own
    # docstring on why), and this doesn't need one either — same
    # "rate limit via Redis, not a persisted column" idiom OTP/login
    # throttling above already use.
    WISHLIST_ALERT_COOLDOWN_SECONDS: int = 24 * 60 * 60  # 24 hours

    # --- CORS ---
    CORS_ORIGINS: list[AnyHttpUrl] = []

    # --- Payments (Razorpay — D6/OQ1: pending stakeholder confirmation) ---
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = ""
    # Overridable ONLY outside staging/production — the e2e suite points it at
    # a fake gateway (scripts/fake_razorpay.py). Real environments must talk
    # to the real API, enforced below.
    RAZORPAY_API_BASE_URL: str = "https://api.razorpay.com/v1"

    # --- WhatsApp Cloud API ---
    WHATSAPP_PHONE_NUMBER_ID: str = ""
    WHATSAPP_ACCESS_TOKEN: str = ""
    WHATSAPP_BUSINESS_ACCOUNT_ID: str = ""
    # The language code the message templates are registered under in Meta's
    # Business Manager (e.g. "en", "en_US"). A template only resolves under
    # the exact code it was approved with.
    WHATSAPP_TEMPLATE_LANGUAGE: str = "en"
    WHATSAPP_WEBHOOK_VERIFY_TOKEN: str = ""
    # F69 — Meta's per-app secret, used to verify the `X-Hub-Signature-256`
    # HMAC on every incoming webhook POST (whatsapp/router.py). Distinct
    # from WHATSAPP_ACCESS_TOKEN: that authenticates *outbound* calls this
    # app makes to Meta; this authenticates *inbound* calls Meta makes to
    # this app, and it's the only thing standing between a real delivery-
    # status/opt-out webhook and anyone who can guess the URL and forge
    # one — e.g. flipping a stranger's marketing_consent off, or an
    # arbitrary WhatsAppLog row's status.
    WHATSAPP_APP_SECRET: str = ""
    OWNER_WHATSAPP_NUMBER: str = ""  # low_stock_alert / uptime-check target

    # --- Email (OQ3 — provider not yet chosen; SMTP interface for now) ---
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_ADDRESS: str = "orders@example.com"
    SMTP_USE_TLS: bool = True

    # --- OAuth (F18 — Google Sign-In) ---
    # The OAuth "audience" a Google ID token must have been issued for.
    # https://console.cloud.google.com/apis/credentials — a Web
    # application OAuth client ID, not a secret (it's sent to the
    # browser and embedded in the Google Identity Services widget).
    GOOGLE_CLIENT_ID: str = ""

    # --- Media ---
    CLOUDINARY_CLOUD_NAME: str = ""
    CLOUDINARY_API_KEY: str = ""
    CLOUDINARY_API_SECRET: str = ""

    # --- Observability ---
    SENTRY_DSN: str = ""
    LOG_LEVEL: str = "INFO"

    # --- Encryption (OQ4 — bank payout detail encryption) ---
    # App-level column encryption key for store_settings.bank_account_details,
    # pending final confirmation of approach in OQ4.
    FIELD_ENCRYPTION_KEY: str = Field(..., min_length=32)

    @model_validator(mode="after")
    def _reject_unsafe_deployment_config(self) -> "Settings":
        # The customer/staff token boundary (RBAC-4) rests entirely on the
        # two families being signed with *different* secrets — sharing one
        # would let a customer token verify as a staff token.
        if self.CUSTOMER_JWT_SECRET == self.STAFF_JWT_SECRET:
            raise ValueError("CUSTOMER_JWT_SECRET and STAFF_JWT_SECRET must be different")
        # An empty CORS_ORIGINS silently falls back to allowing
        # http://localhost:3000 (see main.py) — fine for local development,
        # never something a real deployment should boot with.
        if self.ENVIRONMENT in ("staging", "production") and not self.CORS_ORIGINS:
            raise ValueError("CORS_ORIGINS must be set explicitly in staging/production")
        if self.ENVIRONMENT in ("staging", "production") and self.RAZORPAY_API_BASE_URL != "https://api.razorpay.com/v1":
            raise ValueError("RAZORPAY_API_BASE_URL may only be overridden outside staging/production")
        if self.ENVIRONMENT == "production":
            if self.DEBUG or self.SQL_ECHO:
                raise ValueError("DEBUG and SQL_ECHO must be disabled in production")
            secrets = (self.CUSTOMER_JWT_SECRET, self.STAFF_JWT_SECRET, self.FIELD_ENCRYPTION_KEY)
            if len(set(secrets)) != 3 or any(
                len(set(secret)) < 10 or any(marker in secret.lower() for marker in ("changeme", "test-", "ci-", "please-ignore"))
                for secret in secrets
            ):
                raise ValueError("Production requires three distinct, randomly generated security secrets")
            if self.JWT_ALGORITHM != "HS256":
                raise ValueError("This deployment uses HS256 signing secrets")
            database = make_url(self.DATABASE_URL)
            if database.get_backend_name() != "postgresql" or database.username == "postgres":
                raise ValueError("Production requires PostgreSQL with a dedicated database role")
            for origin in self.CORS_ORIGINS:
                if origin.scheme != "https" or origin.host in ("localhost", "127.0.0.1") or origin.path not in (None, "/") or origin.query or origin.fragment or origin.username:
                    raise ValueError("Production CORS_ORIGINS must be HTTPS origins, without credentials, paths or queries")
            for name in ("REDIS_URL", "CELERY_BROKER_URL", "CELERY_RESULT_BACKEND"):
                if not getattr(self, name).startswith(("redis://", "rediss://")):
                    raise ValueError(f"{name} must use Redis in production")
            required = (
                "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET",
                "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_ACCESS_TOKEN", "WHATSAPP_APP_SECRET",
                "WHATSAPP_WEBHOOK_VERIFY_TOKEN", "SMTP_HOST", "SMTP_FROM_ADDRESS",
                "CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET",
            )
            missing = [name for name in required if not getattr(self, name).strip()]
            if missing:
                raise ValueError(f"Missing production integrations: {', '.join(missing)}")
            if not self.RAZORPAY_KEY_ID.startswith("rzp_live_"):
                raise ValueError("Production requires a live Razorpay key; use staging for test payments")
            if not self.SMTP_USE_TLS or self.SMTP_FROM_ADDRESS.endswith("@example.com"):
                raise ValueError("Production email requires TLS and a real sender address")
        return self

    @field_validator("ENABLE_DOCS")
    @classmethod
    def docs_disabled_in_production(cls, v: bool, info) -> bool:
        env = info.data.get("ENVIRONMENT")
        if env == "production" and v:
            return False
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()
