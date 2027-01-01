"""add network

For the Network page: what's on your home or office network. Five new tables,
and nothing about the tables that were there changes:

- network_homes: who agreed to scanning and when, which Mac scans, and the
  answers to the questions about the network. At most one per workspace.
- network_macs: the Macs where scanning was turned on, and the one word each
  last said.
- network_scans: each scan, and how it went.
- network_people: simple names to give devices to. Encrypted.
- network_devices: what was found. Its hardware address, addresses, names and
  announcements are encrypted.

The downgrade drops them all, with everything scans found and every answer.

Revision ID: c7e2a9d4f681
Revises: a4d9e6b17c35
Create Date: 2026-12-31 11:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c7e2a9d4f681'
down_revision: Union[str, Sequence[str], None] = 'a4d9e6b17c35'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('network_people',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.JSON(), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_network_people_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('network_people', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_network_people_workspace_id'), ['workspace_id'], unique=False)

    op.create_table('network_devices',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('seen', sa.JSON(), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=True),
    sa.Column('is_router', sa.Boolean(), nullable=False),
    sa.Column('starting', sa.Boolean(), nullable=False),
    sa.Column('first_seen_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('answer', sa.String(length=10), nullable=True),
    sa.Column('answered_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('steps', sa.JSON(none_as_null=True), nullable=True),
    sa.Column('asset_id', sa.Integer(), nullable=True),
    sa.Column('computer_id', sa.Integer(), nullable=True),
    sa.Column('phone_id', sa.Integer(), nullable=True),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('person_id', sa.Integer(), nullable=True),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['asset_id'], ['assets.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['computer_id'], ['devices.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['person_id'], ['network_people.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['phone_id'], ['mobile_devices.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_network_devices_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('network_devices', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_network_devices_asset_id'), ['asset_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_network_devices_computer_id'), ['computer_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_network_devices_last_seen_at'), ['last_seen_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_network_devices_person_id'), ['person_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_network_devices_phone_id'), ['phone_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_network_devices_user_id'), ['user_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_network_devices_workspace_id'), ['workspace_id'], unique=False)

    op.create_table('network_homes',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.Column('agreed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('agreed_by_user_id', sa.Integer(), nullable=True),
    sa.Column('device_id', sa.Integer(), nullable=True),
    sa.Column('first_scan_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('asked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('answers', sa.JSON(none_as_null=True), nullable=True),
    sa.Column('answered_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['agreed_by_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_network_homes_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('network_homes', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_network_homes_device_id'), ['device_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_network_homes_workspace_id'), ['workspace_id'], unique=True)

    op.create_table('network_macs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('checked_in_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('state', sa.String(length=20), nullable=False),
    sa.Column('checker_version', sa.String(length=20), nullable=False),
    sa.Column('stop', sa.Boolean(), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_network_macs_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('network_macs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_network_macs_device_id'), ['device_id'], unique=True)
        batch_op.create_index(batch_op.f('ix_network_macs_workspace_id'), ['workspace_id'], unique=False)

    op.create_table('network_scans',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=True),
    sa.Column('asked_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('asked_by_user_id', sa.Integer(), nullable=True),
    sa.Column('this_is_home', sa.Boolean(), nullable=False),
    sa.Column('state', sa.String(length=10), nullable=False),
    sa.Column('problem', sa.String(length=20), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('found', sa.Integer(), nullable=True),
    sa.Column('new', sa.Integer(), nullable=True),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['asked_by_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_network_scans_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('network_scans', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_network_scans_device_id'), ['device_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_network_scans_workspace_id'), ['workspace_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('network_scans', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_network_scans_workspace_id'))
        batch_op.drop_index(batch_op.f('ix_network_scans_device_id'))

    op.drop_table('network_scans')
    with op.batch_alter_table('network_macs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_network_macs_workspace_id'))
        batch_op.drop_index(batch_op.f('ix_network_macs_device_id'))

    op.drop_table('network_macs')
    with op.batch_alter_table('network_homes', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_network_homes_workspace_id'))
        batch_op.drop_index(batch_op.f('ix_network_homes_device_id'))

    op.drop_table('network_homes')
    with op.batch_alter_table('network_devices', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_network_devices_workspace_id'))
        batch_op.drop_index(batch_op.f('ix_network_devices_user_id'))
        batch_op.drop_index(batch_op.f('ix_network_devices_phone_id'))
        batch_op.drop_index(batch_op.f('ix_network_devices_person_id'))
        batch_op.drop_index(batch_op.f('ix_network_devices_last_seen_at'))
        batch_op.drop_index(batch_op.f('ix_network_devices_computer_id'))
        batch_op.drop_index(batch_op.f('ix_network_devices_asset_id'))

    op.drop_table('network_devices')
    with op.batch_alter_table('network_people', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_network_people_workspace_id'))

    op.drop_table('network_people')
