"""returns.gateway_refund_id

A pentest pass found a gateway refund's own id from Razorpay's response
was discarded entirely — nothing recorded a durable trail of the actual
external event, so there was no way to reconcile a resolved return
against Razorpay's own records, or to notice a resolve_return retry
that slipped past the row lock (a commit failure right after a real
refund had already gone out) and issued a second one.

Revision ID: 5247566f67c2
Revises: b7f3d9a1c542
Create Date: 2026-09-28 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5247566f67c2'
down_revision: Union[str, None] = 'b7f3d9a1c542'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('returns', sa.Column('gateway_refund_id', sa.String(length=100), nullable=True))


def downgrade() -> None:
    op.drop_column('returns', 'gateway_refund_id')
