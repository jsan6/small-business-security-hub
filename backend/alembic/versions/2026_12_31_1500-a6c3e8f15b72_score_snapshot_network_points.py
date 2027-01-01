"""score snapshot network points

One new column, score_snapshots.network_points: the network's part of the
security score. Empty for every score there is, which is what it means: the
network didn't count then. No other value changes.

The downgrade drops it. The scores themselves stay.

Revision ID: a6c3e8f15b72
Revises: d1f4b8c26e90
Create Date: 2026-12-31 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a6c3e8f15b72'
down_revision: Union[str, Sequence[str], None] = 'd1f4b8c26e90'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('score_snapshots', schema=None) as batch_op:
        batch_op.add_column(sa.Column('network_points', sa.Integer(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('score_snapshots', schema=None) as batch_op:
        batch_op.drop_column('network_points')
