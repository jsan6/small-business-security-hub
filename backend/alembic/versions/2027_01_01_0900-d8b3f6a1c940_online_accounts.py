"""online accounts

One new table, online_accounts, for the Accounts page: which online accounts
matter and how well each is protected (app/online_accounts.py). Readable: whose
it is, and when it was added and last looked at. Everything else is encrypted
by the app. It starts empty, and no other value changes.

The downgrade drops it, with the list in it.

Revision ID: d8b3f6a1c940
Revises: e4a8c1f6d273
Create Date: 2027-01-01 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd8b3f6a1c940'
down_revision: Union[str, Sequence[str], None] = 'e4a8c1f6d273'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('online_accounts',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('details', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name='fk_online_accounts_workspace_id', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('online_accounts', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_online_accounts_user_id'), ['user_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_online_accounts_workspace_id'), ['workspace_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('online_accounts', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_online_accounts_workspace_id'))
        batch_op.drop_index(batch_op.f('ix_online_accounts_user_id'))

    op.drop_table('online_accounts')
