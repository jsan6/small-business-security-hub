"""add bad days

For "I think I got hacked": where someone is in the steps, so they can carry on
later or on another device (app/bad_day.py).

bad_days: at most one row for each person. Readable: whose it is, when it
started, changed and finished, and whether an owner is told. Encrypted: what
they answered and did. Rows are deleted 30 days after the last change.

No existing table changes. The downgrade drops this one, and the progress in it.

Revision ID: a4d9e6b17c35
Revises: f3b7a91d5c28
Create Date: 2026-12-31 02:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a4d9e6b17c35'
down_revision: Union[str, Sequence[str], None] = 'f3b7a91d5c28'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('bad_days',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('changed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('owner_told', sa.Boolean(), server_default=sa.false(), nullable=False),
    sa.Column('answers', sa.JSON(), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_bad_days_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('bad_days', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_bad_days_user_id'), ['user_id'], unique=True)
        batch_op.create_index(batch_op.f('ix_bad_days_workspace_id'), ['workspace_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('bad_days', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_bad_days_workspace_id'))
        batch_op.drop_index(batch_op.f('ix_bad_days_user_id'))

    op.drop_table('bad_days')
