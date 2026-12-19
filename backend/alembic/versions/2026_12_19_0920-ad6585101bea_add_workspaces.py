"""add workspaces

Every customer's data now belongs to a workspace (see app/tenancy.py).
Existing data all goes into one workspace, so a copy keeps working as before.

Revision ID: ad6585101bea
Revises: ffe9f15eaa3c
Create Date: 2026-12-19 05:02:41.512007

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ad6585101bea'
down_revision: Union[str, Sequence[str], None] = 'ffe9f15eaa3c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Tables whose rows belong to a workspace. audit_events may hold events that
# belong to none (a failed sign-in for an unknown email).
REQUIRED = (
    "users", "assets", "control_assessments", "risks", "remediation_actions",
    "score_snapshots", "workspace_settings", "reminder_states",
    "devices", "device_reports", "device_pairing_codes",
)
OPTIONAL = ("audit_events",)

EXISTING_WORKSPACE_ID = 1


def upgrade() -> None:
    op.create_table(
        'workspaces',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )

    connection = op.get_bind()
    has_data = any(
        connection.execute(sa.text(f"SELECT 1 FROM {table} LIMIT 1")).first()
        for table in (*REQUIRED, *OPTIONAL)
    )
    # A new, empty copy gets its first workspace when its first account is made.
    if has_data:
        connection.execute(
            sa.text("INSERT INTO workspaces (id, created_at) VALUES (:id, CURRENT_TIMESTAMP)"),
            {"id": EXISTING_WORKSPACE_ID},
        )

    for table in (*REQUIRED, *OPTIONAL):
        with op.batch_alter_table(table) as batch_op:
            batch_op.add_column(sa.Column('workspace_id', sa.Integer(), nullable=True))

        if has_data:
            connection.execute(
                sa.text(f"UPDATE {table} SET workspace_id = :id"), {"id": EXISTING_WORKSPACE_ID}
            )

        with op.batch_alter_table(table) as batch_op:
            if table in REQUIRED:
                batch_op.alter_column('workspace_id', existing_type=sa.Integer(), nullable=False)
            batch_op.create_index(
                f'ix_{table}_workspace_id', ['workspace_id'], unique=table == "workspace_settings"
            )
            batch_op.create_foreign_key(
                f'fk_{table}_workspace_id', 'workspaces', ['workspace_id'], ['id'], ondelete='CASCADE'
            )


def downgrade() -> None:
    connection = op.get_bind()
    count = connection.execute(sa.text("SELECT COUNT(*) FROM workspaces")).scalar()
    if count > 1:
        # Without workspaces, every customer's data would be one shared pool.
        raise RuntimeError(
            f"This database has {count} workspaces. Downgrading would merge their data, "
            "so it has been stopped. Nothing was changed."
        )

    for table in (*REQUIRED, *OPTIONAL):
        with op.batch_alter_table(table) as batch_op:
            batch_op.drop_constraint(f'fk_{table}_workspace_id', type_='foreignkey')
            batch_op.drop_index(f'ix_{table}_workspace_id')
            batch_op.drop_column('workspace_id')

    # Before workspaces, the one settings row had id 1.
    connection.execute(sa.text("UPDATE workspace_settings SET id = 1"))
    op.drop_table('workspaces')
