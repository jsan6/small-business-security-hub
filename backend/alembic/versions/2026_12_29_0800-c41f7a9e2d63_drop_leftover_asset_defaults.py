"""drop leftover asset defaults

Databases from before Alembic have defaults in the database itself for
assets.criticality ('medium') and assets.status ('active'), from the old
app.migrate_assets script. Databases made by the migrations never had them,
and the app always fills in both values itself, so they do nothing. Removing
them makes every database the same before PostgreSQL. No record changes.

Revision ID: c41f7a9e2d63
Revises: 194db64dc380
Create Date: 2026-12-29 08:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c41f7a9e2d63'
down_revision: Union[str, Sequence[str], None] = '194db64dc380'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('assets', schema=None) as batch_op:
        batch_op.alter_column(
            'criticality', existing_type=sa.String(length=20), existing_nullable=False, server_default=None
        )
        batch_op.alter_column(
            'status', existing_type=sa.String(length=30), existing_nullable=False, server_default=None
        )


def downgrade() -> None:
    """Nothing to undo: databases made by the migrations never had these defaults."""
