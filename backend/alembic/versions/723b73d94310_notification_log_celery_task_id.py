"""notification log celery_task_id (N4)

A pentest pass found Celery's own at-least-once delivery guarantee (a
worker crash after a send succeeds but before the broker gets the ack
redelivers the exact same task, same task id) had nothing in
whatsapp_logs/email_logs to catch it — dispatch had no dedup check at
all, so a redelivered task sent the same WhatsApp message or email
twice.

Adds a nullable, indexed celery_task_id to both log tables, set from
the bound task's own `self.request.id`
(app/tasks/notification_tasks.py). whatsapp/service.py::send_template
and notifications/service.py::send_email now check for an existing row
with the same celery_task_id already marked SENT before sending again;
a QUEUED row from a prior attempt that never reached SENT (crashed
before calling the client) is correctly retried, not skipped.

Revision ID: 723b73d94310
Revises: 1bc05ed383d6
Create Date: 2026-09-23 14:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '723b73d94310'
down_revision: Union[str, None] = '1bc05ed383d6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('whatsapp_logs', sa.Column('celery_task_id', sa.String(length=155), nullable=True))
    op.create_index('ix_whatsapp_logs_celery_task_id', 'whatsapp_logs', ['celery_task_id'])

    op.add_column('email_logs', sa.Column('celery_task_id', sa.String(length=155), nullable=True))
    op.create_index('ix_email_logs_celery_task_id', 'email_logs', ['celery_task_id'])


def downgrade() -> None:
    op.drop_index('ix_email_logs_celery_task_id', table_name='email_logs')
    op.drop_column('email_logs', 'celery_task_id')

    op.drop_index('ix_whatsapp_logs_celery_task_id', table_name='whatsapp_logs')
    op.drop_column('whatsapp_logs', 'celery_task_id')
