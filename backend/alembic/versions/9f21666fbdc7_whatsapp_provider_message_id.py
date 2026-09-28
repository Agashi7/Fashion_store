"""F69: whatsapp_logs.provider_message_id + widen status column

A pentest pass found nothing ever consumed WHATSAPP_WEBHOOK_VERIFY_TOKEN
— "sent" only ever meant Meta's Cloud API accepted the call, never that
a phone actually received the message; a later delivery failure was
invisible. The new status-callback webhook (app/modules/whatsapp/router.py)
matches an incoming status update back to its own send by Meta's own
message id, which nothing on this table captured before now — the return
value of client.py::send_template_message's own successful call was
simply discarded.

Live verification against real Postgres caught a second, related bug
this same round would otherwise have shipped: the original WP07 migration
(cb8719da2b49) let Alembic's autogenerate size `status` to fit only
'QUEUED'/'SENT'/'FAILED' — a bare VARCHAR(6), since
`Enum(WhatsAppStatus, native_enum=False)` stores each member's *name*, not
its `.value`. Adding `DELIVERED` (9 characters) without widening the
column raised a real `StringDataRightTruncation` the very first time the
new webhook tried to write it — SQLite's test database enforces no such
length, so the test suite alone never caught it. Widened generously
(32 chars) so a future longer status name doesn't hit the same wall again.

Revision ID: 9f21666fbdc7
Revises: a1c4e9f27d3b
Create Date: 2026-09-28 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9f21666fbdc7'
down_revision: Union[str, None] = 'a1c4e9f27d3b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('whatsapp_logs', sa.Column('provider_message_id', sa.String(length=128), nullable=True))
    op.create_index(
        op.f('ix_whatsapp_logs_provider_message_id'), 'whatsapp_logs', ['provider_message_id'], unique=False
    )
    op.alter_column(
        'whatsapp_logs', 'status',
        existing_type=sa.String(length=6),
        type_=sa.String(length=32),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        'whatsapp_logs', 'status',
        existing_type=sa.String(length=32),
        type_=sa.String(length=6),
        existing_nullable=False,
    )
    op.drop_index(op.f('ix_whatsapp_logs_provider_message_id'), table_name='whatsapp_logs')
    op.drop_column('whatsapp_logs', 'provider_message_id')
