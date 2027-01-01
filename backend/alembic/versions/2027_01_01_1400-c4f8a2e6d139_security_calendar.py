"""security calendar

One new table, calendar_items: when each thing on a workspace's security calendar
is next, and when it was last done (calendar_api.py). Nothing else changes.

The downgrade drops it: the calendar is off, and its dates are lost.

Revision ID: c4f8a2e6d139
Revises: a7d4b1e9c528
Create Date: 2027-01-01 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c4f8a2e6d139'
down_revision: Union[str, Sequence[str], None] = 'a7d4b1e9c528'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('calendar_items',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('key', sa.String(length=20), nullable=False),
    sa.Column('next_on', sa.Date(), nullable=False),
    sa.Column('done_on', sa.Date(), nullable=True),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_calendar_items_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('workspace_id', 'key', name='uq_calendar_items_workspace_key')
    )
    with op.batch_alter_table('calendar_items', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_calendar_items_workspace_id'), ['workspace_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('calendar_items', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_calendar_items_workspace_id'))

    op.drop_table('calendar_items')
