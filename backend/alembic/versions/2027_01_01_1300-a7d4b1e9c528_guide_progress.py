"""guide progress

One new table, guide_progress: which steps of a guide someone did (encrypted),
and when they want a reminder (guides.py). Nothing else changes.

The downgrade drops it: saved progress is lost.

Revision ID: a7d4b1e9c528
Revises: f2a6c8d1e475
Create Date: 2027-01-01 13:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a7d4b1e9c528'
down_revision: Union[str, Sequence[str], None] = 'f2a6c8d1e475'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('guide_progress',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('guide', sa.String(length=40), nullable=False),
    sa.Column('details', sa.JSON(), nullable=False),
    sa.Column('remind_on', sa.Date(), nullable=True),
    sa.Column('changed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_guide_progress_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'guide', name='uq_guide_progress_user_guide')
    )
    with op.batch_alter_table('guide_progress', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_guide_progress_workspace_id'), ['workspace_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('guide_progress', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_guide_progress_workspace_id'))

    op.drop_table('guide_progress')
