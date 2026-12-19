"""add risk updated_at

Revision ID: 7a1e3c9d4b20
Revises: 05cb5a666182
Create Date: 2026-12-19 09:00:00

Existing risks get the time of their latest audit log entry (created or
changed), or their created time if there is none, so "days since updated"
is right from the start.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7a1e3c9d4b20'
down_revision: Union[str, Sequence[str], None] = '05cb5a666182'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('risks', schema=None) as batch_op:
        batch_op.add_column(sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True))

    op.execute(
        """
        UPDATE risks SET updated_at = COALESCE(
            (
                SELECT MAX(audit_events.occurred_at) FROM audit_events
                WHERE audit_events.entity_type = 'risk'
                  AND audit_events.entity_id = CAST(risks.id AS VARCHAR(40))
            ),
            risks.created_at
        )
        """
    )
    # Rows with no created_at either (shouldn't happen) get the migration time.
    op.execute("UPDATE risks SET updated_at = CURRENT_TIMESTAMP WHERE updated_at IS NULL")

    with op.batch_alter_table('risks', schema=None) as batch_op:
        batch_op.alter_column('updated_at', existing_type=sa.DateTime(timezone=True), nullable=False)


def downgrade() -> None:
    with op.batch_alter_table('risks', schema=None) as batch_op:
        batch_op.drop_column('updated_at')
