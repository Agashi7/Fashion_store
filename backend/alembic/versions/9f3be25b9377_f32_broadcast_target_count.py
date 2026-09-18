"""F32: broadcast target_count

Revision ID: 9f3be25b9377
Revises: a019bd565ee3
Create Date: 2026-09-18 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9f3be25b9377'
down_revision: Union[str, None] = 'a019bd565ee3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('broadcasts', sa.Column('target_count', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('broadcasts', 'target_count')
