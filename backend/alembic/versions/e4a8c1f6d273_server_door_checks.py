"""server door checks

One new table, server_door_checks: for a domain whose server you proved is
yours, which doors were open and which you said should be (encrypted by the
app). It starts empty, and no other value changes.

The downgrade drops it, with the results in it.

Revision ID: e4a8c1f6d273
Revises: b9f2d7a4c518
Create Date: 2026-12-31 17:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e4a8c1f6d273'
down_revision: Union[str, Sequence[str], None] = 'b9f2d7a4c518'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('server_door_checks',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('domain_id', sa.Integer(), nullable=False),
    sa.Column('agreed_by_user_id', sa.Integer(), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('results', sa.JSON(), nullable=False),
    sa.Column('results_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['agreed_by_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['domain_id'], ['domains.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_server_door_checks_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('server_door_checks', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_server_door_checks_domain_id'), ['domain_id'], unique=True)
        batch_op.create_index(batch_op.f('ix_server_door_checks_workspace_id'), ['workspace_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('server_door_checks', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_server_door_checks_workspace_id'))
        batch_op.drop_index(batch_op.f('ix_server_door_checks_domain_id'))

    op.drop_table('server_door_checks')
