"""breach watches

One new table, breach_watches: email addresses someone asked to be checked for
data breaches, and what was found (both encrypted). Nothing else changes, and
nothing is checked unless breach alerts are switched on (breach_watch.py).

The downgrade drops it: what was watched is lost.

Revision ID: c9e4a7b2d583
Revises: b5d2f9a7c314
Create Date: 2027-01-01 11:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c9e4a7b2d583'
down_revision: Union[str, Sequence[str], None] = 'b5d2f9a7c314'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('breach_watches',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('details', sa.JSON(), nullable=False),
    sa.Column('agreed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('checked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_breach_watches_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('breach_watches', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_breach_watches_user_id'), ['user_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_breach_watches_workspace_id'), ['workspace_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('breach_watches', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_breach_watches_workspace_id'))
        batch_op.drop_index(batch_op.f('ix_breach_watches_user_id'))

    op.drop_table('breach_watches')
