"""device apps

One new table, device_apps: the versions of a few well-known apps on a paired Mac
(encrypted), from its checker's reports (app_watch.py). Nothing else changes.

The downgrade drops it: the next report after an upgrade fills it again.

Revision ID: e6b3d9f1a742
Revises: c4f8a2e6d139
Create Date: 2027-01-01 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e6b3d9f1a742'
down_revision: Union[str, Sequence[str], None] = 'c4f8a2e6d139'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('device_apps',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('apps', sa.JSON(), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_device_apps_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('device_apps', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_device_apps_device_id'), ['device_id'], unique=True)
        batch_op.create_index(batch_op.f('ix_device_apps_workspace_id'), ['workspace_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('device_apps', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_device_apps_workspace_id'))
        batch_op.drop_index(batch_op.f('ix_device_apps_device_id'))

    op.drop_table('device_apps')
