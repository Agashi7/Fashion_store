"""order item discount amount

A pentest pass found `returns/service.py::resolve_return` refunded
`price_at_purchase * quantity` — the pre-discount list price — with no
regard for any coupon applied at placement, letting a buy-then-return
cycle on a discounted order mint real money (proved live: paid Rs 1696,
credited Rs 2000). Snapshotting each line's own share of the order's
coupon discount at placement (the same "freeze the truth now, read it
back later" reasoning `price_at_purchase` itself already exists for)
lets a return refund what that specific line actually cost, without
re-deriving coupon scope eligibility against possibly-changed product/
category data months later.

Existing rows default to 0 — an order placed before this migration has
no way to recover its historical per-line split, so a return on one of
those still refunds full price. Only newly placed orders get an
accurate split.

Revision ID: 6a9245cd73bc
Revises: 9f3be25b9377
Create Date: 2026-09-22 15:58:55.136537

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6a9245cd73bc'
down_revision: Union[str, None] = '9f3be25b9377'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'order_items',
        sa.Column('discount_amount', sa.Numeric(10, 2), server_default='0', nullable=False),
    )


def downgrade() -> None:
    op.drop_column('order_items', 'discount_amount')
