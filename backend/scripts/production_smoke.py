"""Opt-in smoke checks against an isolated, migrated PostgreSQL/Redis pair.

Refuses production/staging: this creates synthetic rows (rolled back) and
starts a real worker on a unique queue. Never use a live customer database.
Run after `alembic upgrade head`, with ENVIRONMENT=test.
"""
import json
import os
import subprocess
import sys
import uuid

from celery import Celery
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.base_all import Base
from app.modules.compliance.service import anonymize_customer
from app.modules.customers.models import Customer


def database_checks(engine):
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.execute(text("""
                INSERT INTO staff (id, name, phone, password_hash, role, is_active, created_at)
                VALUES ('smoke-staff', 'Synthetic', '+919999900001', 'not-a-password', 'OWNER', true, now())
            """))
            connection.execute(text("""
                INSERT INTO audit_log (id, staff_id, action, entity_type, entity_id, created_at)
                VALUES ('smoke-audit', 'smoke-staff', 'smoke', 'smoke', 'smoke', now())
            """))
            for sql in (
                "UPDATE audit_log SET action='forged' WHERE id='smoke-audit'",
                "DELETE FROM audit_log WHERE id='smoke-audit'",
                "TRUNCATE audit_log",
            ):
                savepoint = connection.begin_nested()
                try:
                    connection.execute(text(sql))
                except DBAPIError as exc:
                    assert "immutable" in str(exc), "Mutation failed for an unexpected reason"
                else:
                    raise AssertionError(f"Audit mutation was allowed: {sql}")
                finally:
                    savepoint.rollback()
            connection.execute(text("SET LOCAL app.audit_redaction = 'true'"))
            savepoint = connection.begin_nested()
            try:
                connection.execute(text("UPDATE audit_log SET action='forged' WHERE id='smoke-audit'"))
            except DBAPIError as exc:
                assert "immutable" in str(exc), "Mutation failed for an unexpected reason"
            else:
                raise AssertionError("Redaction flag allowed an arbitrary audit rewrite")
            finally:
                savepoint.rollback()
            # Legitimate privacy redaction must still work, with every other
            # field preserved. Table inserts apply the models' Python defaults.
            tables = Base.metadata.tables
            connection.execute(tables["customers"].insert().values(
                id="smoke-customer", phone="+919999900002", is_active=True))
            connection.execute(tables["addresses"].insert().values(
                id="smoke-address", customer_id="smoke-customer", line1="Synthetic",
                city="Synthetic", state="Tamil Nadu", pincode="628501"))
            connection.execute(tables["orders"].insert().values(
                id="smoke-order", customer_id="smoke-customer", address_id="smoke-address",
                subtotal=100, total=100, tax_type="intra_state"))
            connection.execute(tables["audit_log"].insert().values(
                id="smoke-redaction", staff_id="smoke-staff", action="order.create_manual",
                entity_type="order", entity_id="smoke-order",
                after_value_json='{"customer_phone":"+919999900002","delivery_method":"cod"}'))
            with Session(bind=connection, autoflush=False, join_transaction_mode="create_savepoint") as db:
                anonymize_customer(db, db.get(Customer, "smoke-customer"))
                db.flush()
                redacted = db.execute(text("SELECT after_value_json FROM audit_log WHERE id='smoke-redaction'")).scalar_one()
                assert json.loads(redacted) == {"customer_phone": None, "delivery_method": "cod"}
        finally:
            transaction.rollback()


def worker_check(redis_url):
    queue = f"readiness-{uuid.uuid4().hex}"
    env = dict(os.environ, ENVIRONMENT="local", CELERY_BROKER_URL=redis_url, CELERY_RESULT_BACKEND=redis_url)
    worker = subprocess.Popen(
        [sys.executable, "-m", "celery", "-A", "app.tasks.celery_app", "worker", "--pool=solo",
         "--concurrency=1", "--without-gossip", "--without-mingle", "--without-heartbeat",
         "--loglevel=ERROR", "-Q", queue], env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    app = Celery("readiness", broker=redis_url, backend=redis_url)
    result = None
    try:
        result = app.send_task("app.tasks.celery_app.ping", queue=queue)
        assert result.get(timeout=30) == "pong", "Worker did not return pong"
    finally:
        if result is not None:
            result.forget()
        worker.terminate()
        try:
            worker.wait(timeout=10)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.wait(timeout=5)
        app.close()


def main():
    settings = get_settings()
    if settings.ENVIRONMENT != "test" or not settings.DATABASE_URL.startswith("postgresql"):
        raise SystemExit("Use ENVIRONMENT=test and a disposable PostgreSQL database")
    engine = create_engine(settings.DATABASE_URL)
    try:
        database_checks(engine)
    finally:
        engine.dispose()
    worker_check(settings.REDIS_URL)
    print("PostgreSQL audit protections and real Redis/Celery round-trip passed")


if __name__ == "__main__":
    main()
