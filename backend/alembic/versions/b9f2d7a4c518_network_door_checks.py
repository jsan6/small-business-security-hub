"""network door checks

One new table, network_door_checks: for a device you chose, that you agreed,
how the check went, and which doors were open (encrypted by the app). It
starts empty, and no other value changes.

The downgrade drops it, with the results in it.

Revision ID: b9f2d7a4c518
Revises: a6c3e8f15b72
Create Date: 2026-12-31 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b9f2d7a4c518'
down_revision: Union[str, Sequence[str], None] = 'a6c3e8f15b72'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('network_door_checks',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('agreed_by_user_id', sa.Integer(), nullable=True),
    sa.Column('asked_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('state', sa.String(length=10), nullable=False),
    sa.Column('problem', sa.String(length=20), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('results', sa.JSON(), nullable=False),
    sa.Column('results_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['agreed_by_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['device_id'], ['network_devices.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_network_door_checks_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('network_door_checks', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_network_door_checks_device_id'), ['device_id'], unique=True)
        batch_op.create_index(batch_op.f('ix_network_door_checks_workspace_id'), ['workspace_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('network_door_checks', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_network_door_checks_workspace_id'))
        batch_op.drop_index(batch_op.f('ix_network_door_checks_device_id'))

    op.drop_table('network_door_checks')
