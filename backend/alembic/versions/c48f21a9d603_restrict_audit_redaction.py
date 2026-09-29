"""Restrict the audit redaction exception and refuse TRUNCATE.

Revision ID: c48f21a9d603
Revises: a73c5e1d9f04
"""
from alembic import op

revision = "c48f21a9d603"
down_revision = "a73c5e1d9f04"
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("""
        CREATE OR REPLACE FUNCTION audit_log_block_mutation() RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'UPDATE' AND current_setting('app.audit_redaction', true) = 'true' THEN
                IF OLD.action = 'order.create_manual' AND OLD.entity_type = 'order'
                   AND (NEW.id, NEW.staff_id, NEW.action, NEW.entity_type, NEW.entity_id,
                        NEW.before_value_json, NEW.created_at)
                       IS NOT DISTINCT FROM
                       (OLD.id, OLD.staff_id, OLD.action, OLD.entity_type, OLD.entity_id,
                        OLD.before_value_json, OLD.created_at)
                   AND jsonb_typeof(OLD.after_value_json::jsonb) = 'object'
                   AND OLD.after_value_json::jsonb ? 'customer_phone'
                   AND NEW.after_value_json::jsonb = jsonb_set(
                       OLD.after_value_json::jsonb, '{customer_phone}', 'null'::jsonb)
                   AND EXISTS (
                       SELECT 1 FROM orders o JOIN customers c ON c.id = o.customer_id
                       WHERE o.id = OLD.entity_id AND c.is_active = false
                   ) THEN
                    RETURN NEW;
                END IF;
            END IF;
            RAISE EXCEPTION 'audit_log rows are immutable (% not permitted)', TG_OP;
        END;
        $$ LANGUAGE plpgsql;
    """)
    op.execute("""
        CREATE TRIGGER audit_log_block_truncate BEFORE TRUNCATE ON audit_log
        FOR EACH STATEMENT EXECUTE FUNCTION audit_log_block_mutation();
    """)


def downgrade():
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("DROP TRIGGER IF EXISTS audit_log_block_truncate ON audit_log")
    op.execute("""
        CREATE OR REPLACE FUNCTION audit_log_block_mutation() RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'UPDATE' AND current_setting('app.audit_redaction', true) = 'true' THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'audit_log rows are immutable (% not permitted)', TG_OP;
        END;
        $$ LANGUAGE plpgsql;
    """)
