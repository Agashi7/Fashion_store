"""store_settings return_window_days range check

A pentest pass found `return_window_days` had no upper bound — setting
it to 1_000_000_000 made every return request crash with a raw 500
(`delivered_at + timedelta(days=...)` overflowing Python's own datetime
range in returns/service.py::request_return). Only the owner can change
this setting, so the impact is low, but the same "belt and suspenders,
not just the service layer" reasoning `store_settings`'s own `single_row`
CHECK constraint already documents applies here too:
settings/schemas.py::StoreSettingsUpdateIn now rejects an out-of-range
value at the API layer, and this is the database-level backstop.

Revision ID: d4a8f1c3e9b2
Revises: c7e1a94f2b6d
Create Date: 2026-09-23 11:10:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'd4a8f1c3e9b2'
down_revision: Union[str, None] = 'c7e1a94f2b6d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_check_constraint(
        'return_window_days_range',
        'store_settings',
        'return_window_days >= 1 AND return_window_days <= 365',
    )


def downgrade() -> None:
    op.drop_constraint('return_window_days_range', 'store_settings', type_='check')
