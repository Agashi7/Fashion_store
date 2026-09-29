"""Read-only production checks. Never sends customer messages or payments."""
from redis import Redis
from sqlalchemy import create_engine, text

from alembic.config import Config
from alembic.script import ScriptDirectory
from app.core.config import get_settings


def main():
    try:
        settings = get_settings()
        if settings.ENVIRONMENT != "production":
            raise ValueError("Use production settings")
        engine = create_engine(settings.DATABASE_URL, connect_args={"connect_timeout": 5})
        try:
            with engine.connect() as db:
                role = db.execute(text("""
                    SELECT rolsuper OR rolcreaterole OR rolcreatedb OR rolbypassrls
                    FROM pg_roles WHERE rolname = current_user
                """)).scalar_one()
                owns_tables = db.execute(text("""
                    SELECT count(*) FROM pg_tables
                    WHERE schemaname = 'public' AND tableowner = current_user
                """)).scalar_one()
                if role or owns_tables:
                    raise ValueError("Runtime database role must not be privileged or own tables")
                if db.execute(text("SELECT has_table_privilege(current_user, 'audit_log', 'TRUNCATE')")).scalar_one():
                    raise ValueError("Runtime role must not have TRUNCATE on audit_log")
                revision = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
                if revision != ScriptDirectory.from_config(Config("alembic.ini")).get_current_head():
                    raise ValueError("Database migration revision does not match this release")
                trigger_count = db.execute(text("""
                    SELECT count(*) FROM pg_trigger WHERE tgrelid = 'audit_log'::regclass
                    AND tgname IN ('audit_log_block_update', 'audit_log_block_delete', 'audit_log_block_truncate')
                    AND tgenabled = 'O'
                """)).scalar_one()
                if trigger_count != 3:
                    raise ValueError("Audit integrity triggers are missing or disabled")
        finally:
            engine.dispose()
        for url in (settings.REDIS_URL, settings.CELERY_BROKER_URL, settings.CELERY_RESULT_BACKEND):
            with Redis.from_url(url, socket_connect_timeout=3, socket_timeout=3) as client:
                client.ping()
        from app.tasks.celery_app import celery_app
        if not celery_app.control.ping(timeout=5):
            raise ValueError("No Celery worker answered the readiness ping")
    except Exception as exc:
        # Library exceptions may include credential-bearing URLs or settings.
        # Do not dump them into release logs.
        print(f"Preflight FAILED ({type(exc).__name__}); check configuration, role grants, migrations, Redis and worker health.")
        return 1
    print("Preflight passed: production configuration, restricted DB role, schema, audit triggers, Redis and worker.")
    print("Live provider delivery, TLS, backups and business-flow acceptance still require staging verification.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
