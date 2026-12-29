"""add two-step sign-in

Three columns on users, all empty to start, so every existing account has
two-step sign-in off and signs in exactly as before:
- two_step_secret: the key the person's authenticator app holds. Plain text
  until step 7 encrypts it; don't deploy before then (docs/deploy.md).
  Sized for the encrypted value and its key id, so step 7 needs no resize.
- two_step_enabled_at: when it was turned on. Empty means off.
- two_step_last_step: the last code accepted, so a code can't be used twice.

And recovery_codes: one-time codes for a lost phone, stored only as SHA-256
hashes, each marked when used.

Revision ID: cbfe084630cf
Revises: 5fb7f3e8cdcb
Create Date: 2026-12-28 19:17:15.891283

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'cbfe084630cf'
down_revision: Union[str, Sequence[str], None] = '5fb7f3e8cdcb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('recovery_codes',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('code_hash', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code_hash')
    )
    with op.batch_alter_table('recovery_codes', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_recovery_codes_user_id'), ['user_id'], unique=False)

    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('two_step_secret', sa.String(length=512), nullable=True))
        batch_op.add_column(sa.Column('two_step_enabled_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('two_step_last_step', sa.Integer(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('two_step_last_step')
        batch_op.drop_column('two_step_enabled_at')
        batch_op.drop_column('two_step_secret')

    with op.batch_alter_table('recovery_codes', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_recovery_codes_user_id'))

    op.drop_table('recovery_codes')
