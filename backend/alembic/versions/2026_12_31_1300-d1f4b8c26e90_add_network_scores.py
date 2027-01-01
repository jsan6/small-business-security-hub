"""add network scores

One new table, network_scores: the network score each time it changes, for "Up 6
since last week". A number and how many checks it's based on; nothing about any
device. Nothing about the tables that were there changes.

The downgrade drops it, with the score's history.

Revision ID: d1f4b8c26e90
Revises: c7e2a9d4f681
Create Date: 2026-12-31 13:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd1f4b8c26e90'
down_revision: Union[str, Sequence[str], None] = 'c7e2a9d4f681'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('network_scores',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('recorded_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('score', sa.Integer(), nullable=True),
    sa.Column('checked', sa.Integer(), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_network_scores_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('network_scores', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_network_scores_recorded_at'), ['recorded_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_network_scores_workspace_id'), ['workspace_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('network_scores', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_network_scores_workspace_id'))
        batch_op.drop_index(batch_op.f('ix_network_scores_recorded_at'))

    op.drop_table('network_scores')
