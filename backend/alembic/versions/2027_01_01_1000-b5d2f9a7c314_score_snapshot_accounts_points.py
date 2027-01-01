"""score snapshot accounts points

One new column, score_snapshots.accounts_points: the online accounts' part of
the security score. Empty for every score there is, which is what it means:
accounts didn't count then. No other value changes.

The downgrade drops it. The scores themselves stay.

Revision ID: b5d2f9a7c314
Revises: d8b3f6a1c940
Create Date: 2027-01-01 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b5d2f9a7c314'
down_revision: Union[str, Sequence[str], None] = 'd8b3f6a1c940'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('score_snapshots', schema=None) as batch_op:
        batch_op.add_column(sa.Column('accounts_points', sa.Integer(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('score_snapshots', schema=None) as batch_op:
        batch_op.drop_column('accounts_points')
