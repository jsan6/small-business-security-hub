"""leaving checklists

One new table, leavings: what to take back from someone who leaves a business
(encrypted, leaving.py). Nothing else changes.

The downgrade drops it, and with it the lists.

Revision ID: b9e2c7a5d148
Revises: e6b3d9f1a742
Create Date: 2027-01-01 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b9e2c7a5d148'
down_revision: Union[str, Sequence[str], None] = 'e6b3d9f1a742'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('leavings',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('details', sa.JSON(), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_leavings_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('leavings', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_leavings_user_id'), ['user_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_leavings_workspace_id'), ['workspace_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('leavings', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_leavings_workspace_id'))
        batch_op.drop_index(batch_op.f('ix_leavings_user_id'))

    op.drop_table('leavings')
