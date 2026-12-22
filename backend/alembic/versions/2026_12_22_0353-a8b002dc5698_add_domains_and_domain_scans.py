"""add domains and domain scans

Domain checks (see app/domain_checks.py): the domains each workspace checks,
with its own verification code, and the results of each check. Results hold
status codes and short reasons only, never response bodies.

Revision ID: a8b002dc5698
Revises: 1780971f8ddc
Create Date: 2026-12-22 03:53:16.728448

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a8b002dc5698'
down_revision: Union[str, Sequence[str], None] = '1780971f8ddc'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('domains',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=253), nullable=False),
    sa.Column('verification_code', sa.String(length=64), nullable=False),
    sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('added_by_user_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['added_by_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_domains_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('workspace_id', 'name', name='uq_domains_workspace_name')
    )
    with op.batch_alter_table('domains', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_domains_workspace_id'), ['workspace_id'], unique=False)

    op.create_table('domain_scans',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('domain_id', sa.Integer(), nullable=False),
    sa.Column('run_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('score', sa.Integer(), nullable=True),
    sa.Column('results', sa.JSON(), nullable=False),
    sa.Column('certificate_expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('run_by_user_id', sa.Integer(), nullable=True),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['domain_id'], ['domains.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['run_by_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_domain_scans_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('domain_scans', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_domain_scans_domain_id'), ['domain_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_domain_scans_run_at'), ['run_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_domain_scans_workspace_id'), ['workspace_id'], unique=False)



def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('domain_scans', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_domain_scans_workspace_id'))
        batch_op.drop_index(batch_op.f('ix_domain_scans_run_at'))
        batch_op.drop_index(batch_op.f('ix_domain_scans_domain_id'))

    op.drop_table('domain_scans')
    with op.batch_alter_table('domains', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_domains_workspace_id'))

    op.drop_table('domains')
