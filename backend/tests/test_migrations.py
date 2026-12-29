from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from app import models  # noqa: F401
from app.database import Base, engine
from tests.conftest import alembic_config


def test_migrations_match_models():
    """Fails if a model changed without a matching Alembic migration."""
    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection,
            opts={"compare_type": True, "render_as_batch": True},
        )
        diff = compare_metadata(context, Base.metadata)

    assert diff == [], (
        "Models and migrations are out of sync. Run "
        "`alembic revision --autogenerate -m \"...\"` from backend/.\n"
        f"{diff}"
    )


def test_downgrade_and_upgrade_round_trip():
    config = alembic_config()
    command.downgrade(config, "base")
    command.upgrade(config, "head")


def test_risk_updated_at_backfills_from_the_audit_log(tmp_path):
    """Risks from before the column get their latest audit time, else created_at."""
    from sqlalchemy import create_engine, text

    file_engine = create_engine(f"sqlite:///{tmp_path / 'backfill.db'}")

    def upgrade(revision):
        with file_engine.begin() as connection:
            config = alembic_config()
            config.attributes["connection"] = connection
            command.upgrade(config, revision)

    try:
        upgrade("05cb5a666182")
        with file_engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO risks (id, title, description, likelihood, impact, status, created_at) VALUES "
                "(1, 'Audited', 'd', 'low', 'low', 'open', '2026-01-01 00:00:00.000000'),"
                "(2, 'Quiet', 'd', 'low', 'low', 'open', '2026-02-01 00:00:00.000000')"
            ))
            connection.execute(text(
                "INSERT INTO audit_events (occurred_at, action, entity_type, entity_id, summary) VALUES "
                "('2026-03-01 00:00:00.000000', 'risk.update', 'risk', '1', 'x'),"
                "('2026-01-01 00:00:00.000000', 'risk.create', 'risk', '1', 'x'),"
                "('2026-04-01 00:00:00.000000', 'risk.update', 'risk', '12', 'x')"
            ))

        upgrade("head")

        with file_engine.connect() as connection:
            rows = dict(connection.execute(text("SELECT id, updated_at FROM risks")).all())
    finally:
        file_engine.dispose()

    assert rows[1].startswith("2026-03-01")  # latest audit entry for risk 1
    assert rows[2].startswith("2026-02-01")  # no audit entries: created_at


def _file_database(tmp_path, name):
    from sqlalchemy import create_engine

    file_engine = create_engine(f"sqlite:///{tmp_path / name}")

    def migrate(revision, down=False):
        with file_engine.begin() as connection:
            config = alembic_config()
            config.attributes["connection"] = connection
            (command.downgrade if down else command.upgrade)(config, revision)

    return file_engine, migrate


BEFORE_WORKSPACES = "ffe9f15eaa3c"


def test_workspaces_migration_keeps_existing_data_together(tmp_path):
    """Data from before workspaces, including a paired device, all joins one workspace."""
    from sqlalchemy import text

    file_engine, migrate = _file_database(tmp_path, "existing.db")
    try:
        migrate(BEFORE_WORKSPACES)
        with file_engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO users (id, email, name, password_hash, role, is_active, must_change_password, created_at) "
                "VALUES (1, 'me@example.com', 'Me', 'x', 'owner', 1, 0, '2026-12-01 00:00:00')"
            ))
            connection.execute(text(
                "INSERT INTO devices (id, name, platform, model, os_name, os_version, token_hash, paired_at) "
                "VALUES (1, 'Mac', 'macos', 'Mac', 'macOS', '27', :hash, '2026-12-01 00:00:00')"
            ), {"hash": "a" * 64})
            connection.execute(text(
                "INSERT INTO audit_events (occurred_at, action, summary) VALUES ('2026-12-01 00:00:00', 'auth.login', 'x')"
            ))
        migrate("head")
        with file_engine.connect() as connection:
            assert connection.execute(text("SELECT id FROM workspaces")).scalars().all() == [1]
            for table in ("users", "devices", "audit_events"):
                assert connection.execute(text(f"SELECT DISTINCT workspace_id FROM {table}")).scalars().all() == [1]
            assert connection.execute(text("PRAGMA foreign_key_check")).all() == []

        migrate(BEFORE_WORKSPACES, down=True)
        with file_engine.connect() as connection:
            assert connection.execute(text("SELECT token_hash FROM devices")).scalar() == "a" * 64
    finally:
        file_engine.dispose()


def test_a_new_empty_database_gets_no_workspace_until_setup(tmp_path):
    from sqlalchemy import text

    file_engine, migrate = _file_database(tmp_path, "empty.db")
    try:
        migrate("head")
        with file_engine.connect() as connection:
            assert connection.execute(text("SELECT COUNT(*) FROM workspaces")).scalar() == 0
    finally:
        file_engine.dispose()


def test_downgrade_refuses_to_merge_workspaces(tmp_path):
    import pytest
    from sqlalchemy import text

    file_engine, migrate = _file_database(tmp_path, "two.db")
    try:
        migrate("head")
        with file_engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO workspaces (id, created_at) VALUES (1, '2026-12-01'), (2, '2026-12-02')"
            ))
        with pytest.raises(RuntimeError, match="2 workspaces"):
            migrate(BEFORE_WORKSPACES, down=True)
        with file_engine.connect() as connection:
            assert connection.execute(text("SELECT COUNT(*) FROM workspaces")).scalar() == 2
    finally:
        file_engine.dispose()


def test_failed_sign_ins_with_no_account_forget_what_was_typed(tmp_path):
    """Entries stored before 5fb7f3e8cdcb lose the typed value; real accounts' entries are untouched."""
    from sqlalchemy import create_engine, text

    file_engine = create_engine(f"sqlite:///{tmp_path / 'typed.db'}")

    def upgrade(revision):
        with file_engine.begin() as connection:
            config = alembic_config()
            config.attributes["connection"] = connection
            command.upgrade(config, revision)

    try:
        upgrade("70c4d4b9f83e")
        with file_engine.begin() as connection:
            connection.execute(text("INSERT INTO workspaces (id, created_at) VALUES (1, '2026-12-01 00:00:00.000000')"))
            connection.execute(text(
                "INSERT INTO audit_events (occurred_at, action, summary, actor_email, workspace_id, ip_address) VALUES "
                "('2026-12-20 00:00:00.000000', 'auth.login_failed', 'Failed sign-in for hunter2 typed here', "
                "'hunter2 typed here', NULL, '203.0.113.5'),"
                "('2026-12-20 00:00:00.000000', 'auth.login_failed', 'Failed sign-in for sam@example.com', "
                "'sam@example.com', 1, '203.0.113.6')"
            ))

        upgrade("head")

        with file_engine.connect() as connection:
            rows = connection.execute(text(
                "SELECT workspace_id, summary, actor_email, ip_address FROM audit_events ORDER BY id"
            )).all()
        assert rows[0] == (None, "Failed sign-in with an email that has no account", None, "203.0.113.5")
        assert rows[1] == (1, "Failed sign-in for sam@example.com", "sam@example.com", "203.0.113.6")
    finally:
        file_engine.dispose()


def test_existing_accounts_come_through_two_step_with_it_off(tmp_path):
    """cbfe084630cf adds empty columns and an empty table: nobody's sign-in changes."""
    from sqlalchemy import create_engine, text

    file_engine = create_engine(f"sqlite:///{tmp_path / 'two_step.db'}")

    def migrate(direction, revision):
        with file_engine.begin() as connection:
            config = alembic_config()
            config.attributes["connection"] = connection
            getattr(command, direction)(config, revision)

    try:
        migrate("upgrade", "5fb7f3e8cdcb")
        with file_engine.begin() as connection:
            connection.execute(text("INSERT INTO workspaces (id, created_at) VALUES (1, '2026-12-01 00:00:00.000000')"))
            connection.execute(text(
                "INSERT INTO users (id, workspace_id, email, name, password_hash, role, is_active, "
                "must_change_password, is_admin, created_at) VALUES "
                "(1, 1, 'sam@example.com', 'Sam', 'hash', 'owner', 1, 0, 0, '2026-12-01 00:00:00.000000')"
            ))

        migrate("upgrade", "head")
        with file_engine.connect() as connection:
            row = connection.execute(text(
                "SELECT email, password_hash, two_step_secret, two_step_enabled_at, two_step_last_step FROM users"
            )).one()
            codes = connection.execute(text("SELECT count(*) FROM recovery_codes")).scalar()
        assert row == ("sam@example.com", "hash", None, None, None)
        assert codes == 0

        # And back down, keeping the account.
        migrate("downgrade", "5fb7f3e8cdcb")
        with file_engine.connect() as connection:
            assert connection.execute(text("SELECT email FROM users")).scalar() == "sam@example.com"
            tables = {r[0] for r in connection.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
        assert "recovery_codes" not in tables
    finally:
        file_engine.dispose()


def test_leftover_asset_defaults_go_and_nothing_else_changes(tmp_path):
    """A database from before Alembic ends up the same as a new one, with its assets untouched."""
    import sqlalchemy as sa
    from alembic.operations import Operations

    from app import migration_tools

    file_engine, migrate = _file_database(tmp_path, "leftover.db")
    new_engine, migrate_new = _file_database(tmp_path, "new.db")
    try:
        migrate("194db64dc380")
        with file_engine.begin() as connection:
            with Operations(MigrationContext.configure(connection)).batch_alter_table("assets") as batch_op:
                batch_op.alter_column("criticality", existing_type=sa.String(20), server_default="medium")
                batch_op.alter_column("status", existing_type=sa.String(30), server_default="active")
            connection.execute(sa.text("INSERT INTO workspaces (id, created_at) VALUES (1, '2026-12-01 00:00:00')"))
            # The first asset relies on the defaults; the second has its own values.
            connection.execute(sa.text(
                "INSERT INTO assets (id, workspace_id, name, asset_type, created_at, updated_at) "
                "VALUES (1, 1, 'Laptop', 'laptop', '2026-12-01 00:00:00', '2026-12-02 00:00:00')"
            ))
            connection.execute(sa.text(
                "INSERT INTO assets (id, workspace_id, name, asset_type, criticality, status, notes, created_at, updated_at) "
                "VALUES (2, 1, 'Router', 'network', 'high', 'retired', 'n', '2026-12-01 00:00:00', '2026-12-02 00:00:00')"
            ))

        def assets():
            with file_engine.connect() as connection:
                return connection.execute(sa.text("SELECT * FROM assets ORDER BY id")).mappings().all()

        before = assets()
        assert (before[0]["criticality"], before[0]["status"]) == ("medium", "active")
        leftover = migration_tools.picture(tmp_path / "leftover.db").structure
        assert "DEFAULT" in leftover["column assets.criticality"] and "DEFAULT" in leftover["column assets.status"]

        migrate("c41f7a9e2d63")
        migrate_new("c41f7a9e2d63")
        assert assets() == before
        assert (migration_tools.picture(tmp_path / "leftover.db").structure
                == migration_tools.picture(tmp_path / "new.db").structure)

        migrate("194db64dc380", down=True)  # nothing to undo, and nothing lost
        assert assets() == before
    finally:
        file_engine.dispose()
        new_engine.dispose()
