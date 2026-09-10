"""Sentry initialization — the one piece of third-party observability
tooling worth having at launch (Reconciled Spec, Logging & Observability).
No-ops cleanly when SENTRY_DSN is unset (e.g. local dev).
"""
import sentry_sdk
from sentry_sdk.integrations.celery import CeleryIntegration
from sentry_sdk.integrations.fastapi import FastApiIntegration

from app.core.config import get_settings


def init_sentry() -> None:
    settings = get_settings()
    if not settings.SENTRY_DSN:
        return
    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        environment=settings.ENVIRONMENT,
        integrations=[FastApiIntegration(), CeleryIntegration()],
        traces_sample_rate=0.1,
    )
