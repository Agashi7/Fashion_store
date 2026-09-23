"""returns active order_item unique index

REV-2 ("at most one active return per order item") was only ever
enforced in Python — returns/service.py::request_return's own
select-then-insert check, with no database constraint behind it. A
pentest pass found two return requests submitted at once (a double-tap
is enough) both pass that check and both insert, since nothing serializes
them: proved live, a single Rs 1000 item got credited to a shopper's
wallet *twice*, and a later return request for that same item then
crashed outright (request_return's own check assumed at most one active
row could ever exist).

This partial unique index is the actual fix — only one of
REQUESTED/APPROVED/REFUNDED may exist per order_item_id at a time.
REJECTED is deliberately excluded from the WHERE clause so a rejected
return doesn't block a genuine second attempt at the same item.
request_return now catches the resulting IntegrityError and turns it
into the same clean 409 the pre-existing (now redundant, but harmless)
Python check already gives the non-racing case.

Revision ID: c7e1a94f2b6d
Revises: b3f4c9d2e1a7
Create Date: 2026-09-23 10:05:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c7e1a94f2b6d'
down_revision: Union[str, None] = 'b3f4c9d2e1a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Matches what `Enum(ReturnStatus, native_enum=False)` actually
    # stores — each member's `.name` ("REQUESTED"), not `.value`
    # ("requested"); see the model's own comment.
    op.create_index(
        'uq_returns_active_order_item',
        'returns',
        ['order_item_id'],
        unique=True,
        postgresql_where=sa.text("status IN ('REQUESTED', 'APPROVED', 'REFUNDED')"),
    )


def downgrade() -> None:
    op.drop_index('uq_returns_active_order_item', table_name='returns')
