-- Run as the migration owner AFTER migrations. Create both login roles with
-- unique passwords outside this file. Never use fashion_migrator in services.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE fashion_store TO fashion_app;
GRANT USAGE ON SCHEMA public TO fashion_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO fashion_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO fashion_app;
REVOKE DELETE ON audit_log FROM fashion_app;
REVOKE ALL ON alembic_version FROM fashion_app;
GRANT SELECT ON alembic_version TO fashion_app;
ALTER DEFAULT PRIVILEGES FOR ROLE fashion_migrator IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO fashion_app;
ALTER DEFAULT PRIVILEGES FOR ROLE fashion_migrator IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO fashion_app;
