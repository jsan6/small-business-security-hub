"""encrypt sensitive values

Switches encryption on (step 7; see app/sealing.py). Encrypts two-step secrets,
device reports' checks, phone check answers (and their copies in the audit
log) and domain check results, and names the data key in encryption_keys,
which is what makes the app encrypt everything it saves from here on.

Every value is read back and compared before it's written. Anything unexpected
stops it, and the whole transaction is undone. At home it also only ever works
on a copy, which `manage apply-migrations` checks before swapping it in
(app/switch_on.py). On PostgreSQL the old values stay in dead rows until a
VACUUM FULL, and in earlier snapshots (docs/deploy.md).

Dismissed reminders about failing checks are named after a hash of which
checks failed. That could be guessed, so the key is mixed into it.

The downgrade decrypts everything. It refuses, and changes nothing, if any
value can't be read. The audit entries of both stay.

Revision ID: e8a4c2d97f16
Revises: d6b0f3a8c251
Create Date: 2026-12-30 20:00:00.000000

"""
import hashlib
from collections import Counter
from datetime import datetime, timezone
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa

from app import data_key, sealing


# revision identifiers, used by Alembic.
revision: str = 'e8a4c2d97f16'
down_revision: Union[str, Sequence[str], None] = 'd6b0f3a8c251'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

BATCH = 200

# Written out here, not read from the app, so this migration always does the same.
# (table, column, type, the one entry inside it, what to call one, several)
PLACES = (
    ('users', 'two_step_secret', sa.String(), None, 'two-step sign-in', 'two-step sign-ins'),
    ('device_reports', 'checks', sa.JSON(), None, 'computer report', 'computer reports'),
    ('mobile_checks', 'answers', sa.JSON(), None, 'phone check', 'phone checks'),
    ('domain_scans', 'results', sa.JSON(), None, 'domain check result', 'domain check results'),
    ('audit_events', 'changes', sa.JSON(), 'answers', 'phone check in the audit log', 'phone checks in the audit log'),
)
PHONE_CHECK = 'device.phone_check'

KEYS = sa.table(
    'encryption_keys', sa.column('version', sa.Integer), sa.column('label', sa.String),
    sa.column('fingerprint', sa.String), sa.column('created_at', sa.DateTime(timezone=True)),
)
AUDIT = sa.table(
    'audit_events', sa.column('workspace_id', sa.Integer), sa.column('occurred_at', sa.DateTime(timezone=True)),
    sa.column('actor_email', sa.String), sa.column('action', sa.String), sa.column('entity_type', sa.String),
    sa.column('summary', sa.String), sa.column('user_agent', sa.String),
)
REMINDERS = sa.table('reminder_states', sa.column('id', sa.Integer), sa.column('key', sa.String))


def _start():
    if context.is_offline_mode():
        raise RuntimeError('Refused: this migration has to read the data, so it can\'t be written out as SQL.')
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        # Nothing may be saved unencrypted while this runs.
        names = ', '.join(dict.fromkeys([*(place[0] for place in PLACES), 'reminder_states', 'encryption_keys']))
        op.execute(f'LOCK TABLE {names} IN ACCESS EXCLUSIVE MODE')
    return bind


def _change_every_value(bind, change) -> dict[int | None, Counter]:
    """Replace each value with change(value, table, place, record). Returns {workspace: {place: how many}}."""
    changed: dict[int | None, Counter] = {}
    for name, column, kind, part, *_ in PLACES:
        place = f'{column}.{part}' if part else column
        table = sa.table(name, sa.column('id', sa.Integer), sa.column('workspace_id', sa.Integer),
                         sa.column('action', sa.String), sa.column(column, kind))
        stored = table.c[column]
        after = 0
        while True:
            query = sa.select(table.c.id, table.c.workspace_id, stored).where(table.c.id > after, stored.is_not(None))
            if part:
                query = query.where(table.c.action == PHONE_CHECK)
            rows = bind.execute(query.order_by(table.c.id).limit(BATCH)).all()
            if not rows:
                break
            after = rows[-1][0]
            for number, workspace, whole in rows:
                value = whole.get(part) if part and isinstance(whole, dict) else None if part else whole
                if value is None:
                    continue
                new = change(value, name, place, number)
                bind.execute(sa.update(table).where(table.c.id == number)
                             .values({column: {**whole, part: new} if part else new}))
                changed.setdefault(workspace, Counter())[place] += 1
    return changed


def _log(bind, action: str, what: str, changed: dict[int | None, Counter]) -> None:
    """One entry in each workspace, with its own counts and nothing else."""
    for workspace in bind.execute(sa.text('SELECT id FROM workspaces ORDER BY id')).scalars().all():
        counts = changed.get(workspace, Counter())
        listed = []
        for _, column, _, part, one, several in PLACES:
            if number := counts[f'{column}.{part}' if part else column]:
                listed.append(f'{number:,} {one if number == 1 else several}')
        total = sum(counts.values())
        bind.execute(sa.insert(AUDIT).values(
            workspace_id=workspace, occurred_at=datetime.now(timezone.utc), action=action, entity_type='data_key',
            summary=f'{what}: {total:,} value{"" if total == 1 else "s"}{f" ({', '.join(listed)})" if listed else ""}',
            user_agent='database upgrade',
        ))


def upgrade() -> None:
    """Upgrade schema."""
    bind = _start()
    if bind.execute(sa.select(sa.func.count()).select_from(KEYS)).scalar():
        raise RuntimeError('Refused: this database already names a data key, so it isn\'t in the state this expects.')
    key = data_key.load()  # says what's missing if it isn't here
    if not data_key.works(key):
        raise RuntimeError('Refused: encryption doesn\'t work on this computer.')

    def encrypt(value, table, place, record):
        if sealing.is_sealed(value):
            raise RuntimeError(f'Refused: {table}.{place}, record {record} already looks encrypted.')
        sealed = sealing.seal(value, key, table, place, record)
        if sealing.unseal(sealed, {key.version: key}, table, place, record) != value:
            raise RuntimeError(f'Refused: {table}.{place}, record {record} didn\'t read back the same.')
        return sealed

    changed = _change_every_value(bind, encrypt)
    for number, name in bind.execute(sa.select(REMINDERS.c.id, REMINDERS.c.key)).all():
        if (hidden := sealing.hide_reminder(key, name)) != name:
            bind.execute(sa.update(REMINDERS).where(REMINDERS.c.id == number).values(key=hidden))
    bind.execute(sa.insert(KEYS).values(
        version=key.version, label=key.label, fingerprint=key.fingerprint, created_at=datetime.now(timezone.utc)))
    _log(bind, 'admin.encryption_on', f'Switched on encryption with data key {key.fingerprint}', changed)


def downgrade() -> None:
    """Downgrade schema."""
    bind = _start()
    here = {(key.version, key.fingerprint): key for key in data_key.available()[0]}
    listed = bind.execute(sa.select(KEYS.c.version, KEYS.c.fingerprint)).all()
    keys = {row.version: here[tuple(row)] for row in listed if tuple(row) in here}

    seen: dict[str, set[str]] = {}  # device or phone -> hashes of what failed, to name dismissed reminders as before

    def decrypt(value, table, place, record):
        if not sealing.is_sealed(value):
            raise RuntimeError(f'Refused: {table}.{place}, record {record} isn\'t encrypted, and should be.')
        opened = sealing.unseal(value, keys, table, place, record)
        if table == 'device_reports' and isinstance(opened, list):
            failed = [item['id'] for item in opened if isinstance(item, dict) and item.get('status') == 'fail']
            seen.setdefault('failing', set()).add(_hash(failed))
        elif table == 'mobile_checks' and isinstance(opened, dict):
            seen.setdefault('fix', set()).add(_hash([name for name, answer in opened.items() if answer != 'done']))
        return opened

    changed = _change_every_value(bind, decrypt)
    before = {}
    for kind, start in (('failing', 'device'), ('fix', 'phone')):
        for which in seen.get(kind, ()):
            for key in keys.values():
                hidden = sealing.hide_reminder(key, f'{start}:0:{kind}:{which}').rpartition(':')[2]
                before[(kind, hidden)] = which
    for number, name in bind.execute(sa.select(REMINDERS.c.id, REMINDERS.c.key)).all():
        parts = name.split(':')
        if len(parts) == 4 and (which := before.get((parts[2], parts[3]))):
            bind.execute(sa.update(REMINDERS).where(REMINDERS.c.id == number).values(key=':'.join([*parts[:3], which])))
        # Any other is from a report that's gone. It hides nothing now, and says nothing.
    bind.execute(sa.delete(KEYS))
    _log(bind, 'admin.encryption_off', 'Undid encryption, so values are stored readable again', changed)


def _hash(ids: list[str]) -> str:
    """As app/reminders.py names a set of checks."""
    return hashlib.sha256(','.join(sorted(ids)).encode()).hexdigest()[:16]
