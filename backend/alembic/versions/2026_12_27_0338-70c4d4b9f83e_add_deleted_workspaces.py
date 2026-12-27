"""add deleted workspaces

The only trace a deleted workspace leaves: its old number, when it was
deleted, and how ("owner" or "command line"). No names, emails or device
details, and not part of any workspace, so it survives the deletion.

Revision ID: 70c4d4b9f83e
Revises: 75ce2bf6ad71
Create Date: 2026-12-27 03:38:53.310057

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '70c4d4b9f83e'
down_revision: Union[str, Sequence[str], None] = '75ce2bf6ad71'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('deleted_workspaces',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('workspace_id', sa.Integer(), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('method', sa.String(length=20), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('deleted_workspaces')
