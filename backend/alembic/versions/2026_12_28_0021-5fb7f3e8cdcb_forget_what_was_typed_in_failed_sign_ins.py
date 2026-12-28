"""forget what was typed in failed sign-ins

A failed sign-in with an email that has no account used to keep what was
typed, in the audit entry's description and email. People sometimes type
their password there, so it's removed from the entries already stored; new
ones never keep it (auth.py), and all of them are deleted after 30 days
(login_events.UNKNOWN_ACCOUNT_RETENTION). Data only: no tables change.

Downgrading changes nothing: what was removed can't be put back.

Revision ID: 5fb7f3e8cdcb
Revises: 70c4d4b9f83e
Create Date: 2026-12-28 00:21:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5fb7f3e8cdcb'
down_revision: Union[str, Sequence[str], None] = '70c4d4b9f83e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade data."""
    # Entries for an account that exists are in its workspace; only those with
    # no workspace are for an email that has no account.
    op.execute(sa.text(
        "UPDATE audit_events"
        " SET actor_email = NULL, summary = 'Failed sign-in with an email that has no account'"
        " WHERE action = 'auth.login_failed' AND workspace_id IS NULL"
    ))


def downgrade() -> None:
    """Nothing to undo."""
