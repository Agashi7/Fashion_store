"""analytics_events order_id + unique index (N-analytics)

A pentest pass found `order_placed` analytics events carried no link to
a real order at all — anyone could POST an unlimited number of
fabricated "conversions" with nothing behind them, pushing the
dashboard's conversion rate past 100%. `order_id` (nullable — a VISIT
event never sets it) lets analytics/service.py::record_order_placed
validate a real order exists before recording one, and
get_customer_overview re-check that order's *current* status at read
time (excluding PLACED/CANCELLED) rather than trusting the event alone.

The partial unique index closes the follow-on replay: the same real
order_id submitted twice must not inflate the count either. Same
pattern as data_requests' own "one PENDING per (customer, type)" index
(1bc05ed383d6).

Revision ID: b7f3d9a1c542
Revises: e2a5c8f14d7b
Create Date: 2026-09-28 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b7f3d9a1c542'
down_revision: Union[str, None] = 'e2a5c8f14d7b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('analytics_events', sa.Column('order_id', sa.String(length=36), nullable=True))
    op.create_foreign_key(
        'fk_analytics_events_order_id_orders', 'analytics_events', 'orders', ['order_id'], ['id'],
    )
    op.create_index(
        'uq_analytics_events_order_id',
        'analytics_events',
        ['order_id'],
        unique=True,
        postgresql_where=sa.text('order_id IS NOT NULL'),
    )


def downgrade() -> None:
    op.drop_index('uq_analytics_events_order_id', table_name='analytics_events')
    op.drop_constraint('fk_analytics_events_order_id_orders', 'analytics_events', type_='foreignkey')
    op.drop_column('analytics_events', 'order_id')
