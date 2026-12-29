"""remember when a two-step setup started

One empty column on users: two_step_started_at, when an unfinished two-step
setup made its secret. Within 15 minutes, starting again shows the same key
(so leaving Safari for the authenticator app can't lose it); after that the
hourly job clears the pending secret. Existing rows stay empty, so nothing
changes for anyone, and accounts with two-step on are never touched.

Revision ID: 194db64dc380
Revises: cbfe084630cf
Create Date: 2026-12-28 23:15:18.399934

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '194db64dc380'
down_revision: Union[str, Sequence[str], None] = 'cbfe084630cf'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('two_step_started_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('two_step_started_at')
