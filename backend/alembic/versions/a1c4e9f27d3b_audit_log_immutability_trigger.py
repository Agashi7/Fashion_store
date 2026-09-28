"""audit_log immutability trigger

A pentest pass found nothing in the database itself stopped an
UPDATE or DELETE against audit_log — the application never issues one,
but any database-level access (a compromised credential, a future SQL
injection bug, an operator running an ad-hoc query) could rewrite or
erase the trail with no record of having done so. A BEFORE UPDATE/DELETE
trigger refuses both outright.

One legitimate exception exists: a DPDP deletion request must be able to
redact a customer's own personal data (e.g. a phone number) out of an
audit_log row's stored after_value_json — see
compliance/service.py::_redact_manual_order_audit_logs_for_customer. That
still has to go through this trigger, not around it, so the trigger lets
an UPDATE through only when the current transaction has explicitly set
`app.audit_redaction = 'true'` first (via `SET LOCAL`, so the exception
is scoped to that one transaction and never lingers). DELETE has no such
exception — nothing in this app ever needs to remove an audit_log row.

Postgres-only: SQLite (the test database) has no equivalent trigger
syntax, and every environment that matters for this protection is a
real Postgres deployment.

Revision ID: a1c4e9f27d3b
Revises: 5247566f67c2
Create Date: 2026-09-28 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a1c4e9f27d3b"
down_revision: Union[str, None] = "5247566f67c2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(
        """
        CREATE OR REPLACE FUNCTION audit_log_block_mutation() RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'UPDATE' AND current_setting('app.audit_redaction', true) = 'true' THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'audit_log rows are immutable (% not permitted)', TG_OP;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_log_block_update
        BEFORE UPDATE ON audit_log
        FOR EACH ROW EXECUTE FUNCTION audit_log_block_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_log_block_delete
        BEFORE DELETE ON audit_log
        FOR EACH ROW EXECUTE FUNCTION audit_log_block_mutation();
        """
    )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("DROP TRIGGER IF EXISTS audit_log_block_update ON audit_log;")
    op.execute("DROP TRIGGER IF EXISTS audit_log_block_delete ON audit_log;")
    op.execute("DROP FUNCTION IF EXISTS audit_log_block_mutation();")
