"""store_settings default_tax_rate_percent / cod_token_advance_amount checks

A pentest pass found neither `default_tax_rate_percent` nor
`cod_token_advance_amount` had a lower bound: setting the tax rate to
-50 reduced an order's total instead of taxing it, and setting the COD
advance to -50 created a negative-amount Payment row and passed a
negative paise amount to the payment gateway. Both are now rejected at
the API layer (settings/schemas.py::StoreSettingsUpdateIn); this is the
database-level backstop, same "belt and suspenders" reasoning as
`return_window_days_range` (d4a8f1c3e9b2).

Revision ID: e2a5c8f14d7b
Revises: 723b73d94310
Create Date: 2026-09-23 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'e2a5c8f14d7b'
down_revision: Union[str, None] = '723b73d94310'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_check_constraint(
        'default_tax_rate_percent_non_negative',
        'store_settings',
        'default_tax_rate_percent >= 0',
    )
    op.create_check_constraint(
        'cod_token_advance_amount_positive',
        'store_settings',
        'cod_token_advance_amount > 0',
    )


def downgrade() -> None:
    op.drop_constraint('cod_token_advance_amount_positive', 'store_settings', type_='check')
    op.drop_constraint('default_tax_rate_percent_non_negative', 'store_settings', type_='check')
