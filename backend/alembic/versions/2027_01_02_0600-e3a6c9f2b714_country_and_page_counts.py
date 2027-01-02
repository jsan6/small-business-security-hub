"""country and page counts

Two new columns in workspace_settings: the country a workspace is in (two letters, or
empty when nobody said), and whether pages are counted for its owner (on). One new
table, page_counts: how often each page or main button was used, per week, without who.

The downgrade drops all three, and with them the answers and the counts.

Revision ID: e3a6c9f2b714
Revises: d7c1f4b8e362
Create Date: 2027-01-02 06:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e3a6c9f2b714'
down_revision: Union[str, Sequence[str], None] = 'd7c1f4b8e362'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('workspace_settings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('country', sa.String(length=2), nullable=True))
        batch_op.add_column(sa.Column('count_pages', sa.Boolean(), server_default=sa.true(), nullable=False))

    op.create_table('page_counts',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('week', sa.Date(), nullable=False),
    sa.Column('name', sa.String(length=40), nullable=False),
    sa.Column('times', sa.Integer(), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_page_counts_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('workspace_id', 'week', 'name', name='uq_page_counts_week_name')
    )
    with op.batch_alter_table('page_counts', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_page_counts_workspace_id'), ['workspace_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('page_counts', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_page_counts_workspace_id'))

    op.drop_table('page_counts')
    with op.batch_alter_table('workspace_settings', schema=None) as batch_op:
        batch_op.drop_column('count_pages')
        batch_op.drop_column('country')
