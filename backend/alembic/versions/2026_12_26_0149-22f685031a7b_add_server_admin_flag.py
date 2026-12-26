"""add server admin flag

users.is_admin: the server's admin, separate from workspace roles. False for
everyone; granted only with `python -m app.manage make-admin`.

Revision ID: 22f685031a7b
Revises: cf491f9e7faa
Create Date: 2026-12-26 01:49:41.809885

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '22f685031a7b'
down_revision: Union[str, Sequence[str], None] = 'cf491f9e7faa'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('is_admin', sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('is_admin')

