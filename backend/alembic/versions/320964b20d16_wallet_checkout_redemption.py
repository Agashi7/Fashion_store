"""wallet checkout redemption (F57)

Two schema changes for letting a customer redeem their own wallet
balance at checkout, combinable with a coupon, for either delivery
method, with full coverage skipping the payment step entirely:

- `orders.wallet_amount_used` — how much of an order's total was
  covered by wallet balance, snapshotted at placement the same way
  `discount` snapshots a coupon's contribution. Existing rows default
  to 0 (they predate this feature; none of them used wallet at
  checkout, since there was no way to).

- `wallet_ledger.created_by_staff_id` becomes nullable. Every wallet
  entry before this feature was staff-attributable (a manual
  adjustment or a staff-approved return credit) — a customer
  redeeming their own balance at checkout has no staff to attribute
  it to, the same "NULL means system- or self-service-triggered"
  convention `order_status_log.changed_by_staff_id` already uses.

Revision ID: 320964b20d16
Revises: d4a8f1c3e9b2
Create Date: 2026-09-23 12:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '320964b20d16'
down_revision: Union[str, None] = 'd4a8f1c3e9b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'orders',
        sa.Column('wallet_amount_used', sa.Numeric(10, 2), server_default='0', nullable=False),
    )
    op.alter_column('wallet_ledger', 'created_by_staff_id', existing_type=sa.String(length=36), nullable=True)


def downgrade() -> None:
    op.alter_column('wallet_ledger', 'created_by_staff_id', existing_type=sa.String(length=36), nullable=False)
    op.drop_column('orders', 'wallet_amount_used')
