"""add encryption_keys

One new, empty table. It will hold which data key encrypted values were made
with (version, label and fingerprint, never the key itself). While it's empty,
encryption is off, so this migration encrypts nothing. No existing table or
record is touched, including accounts and two-step sign-in.

The downgrade removes the table. It refuses if the table has a row, because
encrypted values couldn't be read any more without it.

Revision ID: d6b0f3a8c251
Revises: c41f7a9e2d63
Create Date: 2026-12-30 04:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd6b0f3a8c251'
down_revision: Union[str, Sequence[str], None] = 'c41f7a9e2d63'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'encryption_keys',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('label', sa.String(length=20), nullable=False),
        sa.Column('fingerprint', sa.String(length=19), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('retired_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('lost_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('version'),
    )


def downgrade() -> None:
    """Downgrade schema."""
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM encryption_keys')).scalar():
        raise RuntimeError('Refused: encryption is on, and encrypted values need this table to be read.')
    op.drop_table('encryption_keys')
