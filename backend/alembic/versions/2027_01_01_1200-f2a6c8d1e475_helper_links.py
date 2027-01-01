"""helper links

One new table, helper_links: who may see a home's score and to-dos, with the
home's consent (helpers.py). Nothing else changes.

The downgrade drops it: nobody helps any more, and open codes stop working.

Revision ID: f2a6c8d1e475
Revises: c9e4a7b2d583
Create Date: 2027-01-01 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f2a6c8d1e475'
down_revision: Union[str, Sequence[str], None] = 'c9e4a7b2d583'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('helper_links',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('code_hash', sa.String(length=64), nullable=True),
    sa.Column('code_expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('helper_user_id', sa.Integer(), nullable=True),
    sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('looked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['helper_user_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_helper_links_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code_hash')
    )
    with op.batch_alter_table('helper_links', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_helper_links_helper_user_id'), ['helper_user_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_helper_links_workspace_id'), ['workspace_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('helper_links', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_helper_links_workspace_id'))
        batch_op.drop_index(batch_op.f('ix_helper_links_helper_user_id'))

    op.drop_table('helper_links')
