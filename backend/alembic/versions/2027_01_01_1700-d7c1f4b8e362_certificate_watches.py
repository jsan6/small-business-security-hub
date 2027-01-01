"""certificate watches

One new table, certificate_watches: the verified domains whose certificate an owner
wants watched, and what the last look found (certificate_watch.py). Nothing else changes.

The downgrade drops it: nothing is watched any more.

Revision ID: d7c1f4b8e362
Revises: b9e2c7a5d148
Create Date: 2027-01-01 17:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd7c1f4b8e362'
down_revision: Union[str, Sequence[str], None] = 'b9e2c7a5d148'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('certificate_watches',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('domain_id', sa.Integer(), nullable=False),
    sa.Column('checked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('problem', sa.String(length=20), nullable=True),
    sa.Column('next_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['domain_id'], ['domains.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_certificate_watches_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('certificate_watches', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_certificate_watches_domain_id'), ['domain_id'], unique=True)
        batch_op.create_index(batch_op.f('ix_certificate_watches_workspace_id'), ['workspace_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('certificate_watches', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_certificate_watches_workspace_id'))
        batch_op.drop_index(batch_op.f('ix_certificate_watches_domain_id'))

    op.drop_table('certificate_watches')
