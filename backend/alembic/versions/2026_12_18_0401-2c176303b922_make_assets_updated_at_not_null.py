"""make assets updated_at not null

Databases upgraded with app/migrate_assets.py got assets.updated_at as a
nullable column. Backfill it from created_at, then enforce NOT NULL to match
the model. On a database created by the baseline this is a no-op.

Revision ID: 2c176303b922
Revises: aa1032941b31
Create Date: 2026-12-18 04:01:28.479014

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2c176303b922'
down_revision: Union[str, Sequence[str], None] = 'aa1032941b31'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute(
        "UPDATE assets SET updated_at = created_at WHERE updated_at IS NULL"
    )

    with op.batch_alter_table("assets") as batch_op:
        batch_op.alter_column(
            "updated_at",
            existing_type=sa.DateTime(timezone=True),
            nullable=False,
        )


def downgrade() -> None:
    """Downgrade schema.

    The baseline already defines updated_at as NOT NULL, so there is nothing
    to undo; relaxing the constraint would reintroduce the drift.
    """
