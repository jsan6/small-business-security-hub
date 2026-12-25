"""add email preferences

Each person's weekly email summary setting (off unless they turn it on),
their time zone, which week was last handled, and hashes of recent
unsubscribe links. No mail server settings or passwords are stored here.

Revision ID: cf491f9e7faa
Revises: 9e5ed825b1a9
Create Date: 2026-12-25 03:37:46.539947

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'cf491f9e7faa'
down_revision: Union[str, Sequence[str], None] = '9e5ed825b1a9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('email_preferences',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('weekly_summary', sa.Boolean(), nullable=False),
    sa.Column('time_zone', sa.String(length=64), nullable=False),
    sa.Column('last_week', sa.String(length=10), nullable=True),
    sa.Column('last_sent_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_error', sa.String(length=200), nullable=True),
    sa.Column('last_error_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('unsubscribe_hashes', sa.JSON(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_email_preferences_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('email_preferences', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_email_preferences_user_id'), ['user_id'], unique=True)
        batch_op.create_index(batch_op.f('ix_email_preferences_workspace_id'), ['workspace_id'], unique=False)



def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('email_preferences', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_email_preferences_workspace_id'))
        batch_op.drop_index(batch_op.f('ix_email_preferences_user_id'))

    op.drop_table('email_preferences')
