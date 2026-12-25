"""add phones and tablets

Phones and tablets checked by hand (see app/mobile_checks.py): the devices,
and each self-check's answers. Nothing is read from the devices themselves.

Revision ID: 9e5ed825b1a9
Revises: a8b002dc5698
Create Date: 2026-12-25 02:54:37.914399

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9e5ed825b1a9'
down_revision: Union[str, Sequence[str], None] = 'a8b002dc5698'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('mobile_devices',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('owner_user_id', sa.Integer(), nullable=True),
    sa.Column('added_by_user_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['added_by_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['owner_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_mobile_devices_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('mobile_devices', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_mobile_devices_owner_user_id'), ['owner_user_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_mobile_devices_workspace_id'), ['workspace_id'], unique=False)

    op.create_table('mobile_checks',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('mobile_device_id', sa.Integer(), nullable=False),
    sa.Column('checked_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('checked_by_user_id', sa.Integer(), nullable=True),
    sa.Column('os_version', sa.String(length=40), nullable=True),
    sa.Column('done', sa.Integer(), nullable=False),
    sa.Column('not_done', sa.Integer(), nullable=False),
    sa.Column('answers', sa.JSON(), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['checked_by_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['mobile_device_id'], ['mobile_devices.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_mobile_checks_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('mobile_checks', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_mobile_checks_mobile_device_id'), ['mobile_device_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_mobile_checks_workspace_id'), ['workspace_id'], unique=False)



def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('mobile_checks', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_mobile_checks_workspace_id'))
        batch_op.drop_index(batch_op.f('ix_mobile_checks_mobile_device_id'))

    op.drop_table('mobile_checks')
    with op.batch_alter_table('mobile_devices', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_mobile_devices_workspace_id'))
        batch_op.drop_index(batch_op.f('ix_mobile_devices_owner_user_id'))

    op.drop_table('mobile_devices')
