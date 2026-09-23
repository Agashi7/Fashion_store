"""data_requests pending unique index (C2)

A pentest pass found `create_data_request`'s own "any pending request
of this type already?" check was a plain select-then-insert with
nothing serializing it — two submissions fired at once (a double-tap
is enough) both pass the check and both insert, and the admin queue's
own "at most one pending per (customer, type)" assumptions crash on a
third submission afterward.

This partial unique index is the actual fix — only one PENDING request
per (customer_id, type) may exist at a time. COMPLETED/REJECTED rows
are excluded from the WHERE clause so they never block a genuine new
request of the same type. create_data_request now catches the
resulting IntegrityError and turns it into the same clean 409 the
pre-existing (now redundant, but harmless) Python check already gives
the non-racing case.

Revision ID: 1bc05ed383d6
Revises: 320964b20d16
Create Date: 2026-09-23 13:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '1bc05ed383d6'
down_revision: Union[str, None] = '320964b20d16'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Matches what `Enum(DataRequestStatus, native_enum=False)` actually
    # stores — each member's `.name` ("PENDING"), not `.value`
    # ("pending"); confirmed against returns/models.py's own identical
    # gotcha rather than assumed.
    op.create_index(
        'uq_data_requests_pending_per_customer_type',
        'data_requests',
        ['customer_id', 'type'],
        unique=True,
        postgresql_where=sa.text("status = 'PENDING'"),
    )


def downgrade() -> None:
    op.drop_index('uq_data_requests_pending_per_customer_type', table_name='data_requests')
