"""customer phone_verified_at

A pentest pass on the wishlist module found email/password registration
(and Google sign-up) mark a new account `is_verified=True` on nothing
more than an arbitrary, caller-supplied phone number — no OTP step ever
confirms the registrant actually controls it. Combined with the
wishlist's restock/price-drop alerts (Module 1.8), that let an attacker
sign up with a stranger's real number and opt it into WhatsApp alerts,
turning the store's own WhatsApp Business number into a spam vector
against someone who never created an account.

`phone_verified_at` is deliberately distinct from the existing
`is_verified` column (which those two paths already set and which other
code may rely on meaning "not a guest") and is set only by
customers/service.py::verify_otp's own `_get_or_create_customer` call —
the one path that actually proves phone ownership.
wishlist/service.py::add_to_wishlist now requires it before honouring
notify_on_restock/notify_on_discount, and the alert-sending functions
recheck it before every send.

Existing rows default to NULL (unverified) — an account that registered
by email/password or Google before this migration must OTP-verify its
phone before any existing or new wishlist alert opt-in will actually
send.

Revision ID: b3f4c9d2e1a7
Revises: 6a9245cd73bc
Create Date: 2026-09-23 05:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b3f4c9d2e1a7'
down_revision: Union[str, None] = '6a9245cd73bc'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'customers',
        sa.Column('phone_verified_at', sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column('customers', 'phone_verified_at')
