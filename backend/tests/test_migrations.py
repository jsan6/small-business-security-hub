from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from app import models  # noqa: F401
from app.database import Base, engine
from tests.conftest import alembic_config, wipe_database
from tests.databases import blank_database, sqlite_only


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
    wipe_database()


def test_risk_updated_at_backfills_from_the_audit_log():
    """Risks from before the column get their latest audit time, else created_at."""
    from sqlalchemy import text

    file_engine = blank_database()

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

    assert str(rows[1]).startswith("2026-03-01")  # latest audit entry for risk 1
    assert str(rows[2]).startswith("2026-02-01")  # no audit entries: created_at


def _own_database():
    file_engine = blank_database()

    def migrate(revision, down=False):
        with file_engine.begin() as connection:
            config = alembic_config()
            config.attributes["connection"] = connection
            (command.downgrade if down else command.upgrade)(config, revision)

    return file_engine, migrate


BEFORE_WORKSPACES = "ffe9f15eaa3c"


def test_workspaces_migration_keeps_existing_data_together():
    """Data from before workspaces, including a paired device, all joins one workspace."""
    from sqlalchemy import text

    file_engine, migrate = _own_database()
    try:
        migrate(BEFORE_WORKSPACES)
        with file_engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO users (id, email, name, password_hash, role, is_active, must_change_password, created_at) "
                "VALUES (1, 'me@example.com', 'Me', 'x', 'owner', true, false, '2026-12-01 00:00:00')"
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
            if connection.dialect.name == "sqlite":  # PostgreSQL never lets a link break
                assert connection.execute(text("PRAGMA foreign_key_check")).all() == []

        migrate(BEFORE_WORKSPACES, down=True)
        with file_engine.connect() as connection:
            assert connection.execute(text("SELECT token_hash FROM devices")).scalar() == "a" * 64
    finally:
        file_engine.dispose()


def test_a_new_empty_database_gets_no_workspace_until_setup():
    from sqlalchemy import text

    file_engine, migrate = _own_database()
    try:
        migrate("head")
        with file_engine.connect() as connection:
            assert connection.execute(text("SELECT COUNT(*) FROM workspaces")).scalar() == 0
    finally:
        file_engine.dispose()


def test_downgrade_refuses_to_merge_workspaces():
    import pytest
    from sqlalchemy import text

    file_engine, migrate = _own_database()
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


def test_failed_sign_ins_with_no_account_forget_what_was_typed():
    """Entries stored before 5fb7f3e8cdcb lose the typed value; real accounts' entries are untouched."""
    from sqlalchemy import text

    file_engine = blank_database()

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


def test_existing_accounts_come_through_two_step_with_it_off():
    """cbfe084630cf adds empty columns and an empty table: nobody's sign-in changes."""
    from sqlalchemy import inspect, text

    file_engine = blank_database()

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
                "(1, 1, 'sam@example.com', 'Sam', 'hash', 'owner', true, false, false, '2026-12-01 00:00:00.000000')"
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
            tables = inspect(connection).get_table_names()
        assert "recovery_codes" not in tables
    finally:
        file_engine.dispose()


@sqlite_only  # the leftovers only exist in SQLite files from before Alembic
def test_leftover_asset_defaults_go_and_nothing_else_changes():
    """A database from before Alembic ends up the same as a new one, with its assets untouched."""
    import sqlalchemy as sa
    from alembic.operations import Operations

    from app import migration_tools

    file_engine, migrate = _own_database()
    new_engine, migrate_new = _own_database()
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
        leftover = migration_tools.picture(Path(file_engine.url.database)).structure
        assert "DEFAULT" in leftover["column assets.criticality"] and "DEFAULT" in leftover["column assets.status"]

        migrate("c41f7a9e2d63")
        migrate_new("c41f7a9e2d63")
        assert assets() == before
        assert (migration_tools.picture(Path(file_engine.url.database)).structure
                == migration_tools.picture(Path(new_engine.url.database)).structure)

        migrate("194db64dc380", down=True)  # nothing to undo, and nothing lost
        assert assets() == before
    finally:
        file_engine.dispose()
        new_engine.dispose()


def test_adding_bad_days_changes_no_other_table():
    from sqlalchemy import inspect, text

    file_engine, migrate = _own_database()
    try:
        def tables():
            look = inspect(file_engine)
            return {name: sorted(column["name"] for column in look.get_columns(name)) for name in look.get_table_names()}

        migrate("f3b7a91d5c28")
        before = tables()
        migrate("a4d9e6b17c35")
        after = tables()
        assert set(after.pop("bad_days")) == {
            "id", "workspace_id", "user_id", "started_at", "changed_at", "finished_at", "owner_told", "answers"}
        assert after == before
        with file_engine.begin() as connection:
            connection.execute(text("INSERT INTO workspaces (id, created_at) VALUES (1, '2026-12-01 00:00:00')"))
            connection.execute(text(
                "INSERT INTO users (id, workspace_id, email, name, password_hash, role, is_active, must_change_password, "
                "is_admin, created_at) VALUES (1, 1, 'sam@example.com', 'Sam', 'hash', 'owner', true, false, true, "
                "'2026-12-01 00:00:00')"
            ))
            connection.execute(text("INSERT INTO bad_days (workspace_id, user_id, started_at, changed_at, answers) VALUES "
                                    "(1, 1, '2026-12-31 00:00:00', '2026-12-31 00:00:00', '\"shd1.x\"')"))
            assert not connection.execute(text("SELECT owner_told FROM bad_days")).scalar()

        migrate("f3b7a91d5c28", down=True)
        assert tables() == before
        with file_engine.connect() as connection:
            assert connection.execute(text("SELECT COUNT(*) FROM users")).scalar() == 1
    finally:
        file_engine.dispose()


def test_adding_email_codes_leaves_every_account_as_it_was_and_not_confirmed():
    from sqlalchemy import inspect, text

    file_engine, migrate = _own_database()
    try:
        migrate("e8a4c2d97f16")
        with file_engine.begin() as connection:
            connection.execute(text("INSERT INTO workspaces (id, created_at) VALUES (1, '2026-12-01 00:00:00')"))
            connection.execute(text(
                "INSERT INTO users (id, workspace_id, email, name, password_hash, role, is_active, must_change_password, "
                "is_admin, created_at, two_step_secret, two_step_enabled_at) VALUES (1, 1, 'sam@example.com', 'Sam', 'hash', "
                "'owner', true, false, true, '2026-12-01 00:00:00', 'shd1.x', '2026-12-02 00:00:00')"
            ))
            connection.execute(text("INSERT INTO recovery_codes (user_id, code_hash, created_at) VALUES (1, 'h', '2026-12-02 00:00:00')"))

        def everything():
            with file_engine.connect() as connection:
                return [dict(connection.execute(text(f"SELECT * FROM {name}")).mappings().one())
                        for name in ("users", "recovery_codes", "workspaces")]

        before = everything()
        migrate("f3b7a91d5c28")
        after = everything()
        assert (after[0].pop("email_confirmed_at"), bool(after[0].pop("email_confirmed_locally"))) == (None, False)
        assert after == before
        with file_engine.begin() as connection:
            assert connection.execute(text("SELECT COUNT(*) FROM email_codes")).scalar() == 0
            connection.execute(text("UPDATE users SET email_confirmed_at = '2026-12-31 00:00:00'"))
            connection.execute(text("INSERT INTO email_codes (purpose, user_id, created_at, expires_at, tries_left) VALUES "
                                    "('confirm', 1, '2026-12-31 00:00:00', '2026-12-31 00:15:00', 5)"))

        migrate("e8a4c2d97f16", down=True)
        assert everything() == before
        assert "email_codes" not in inspect(file_engine).get_table_names()
    finally:
        file_engine.dispose()


def test_adding_online_accounts_changes_no_other_table():
    from sqlalchemy import inspect

    file_engine, migrate = _own_database()
    try:
        def tables():
            look = inspect(file_engine)
            return {name: sorted(column["name"] for column in look.get_columns(name)) for name in look.get_table_names()}

        migrate("e4a8c1f6d273")
        before = tables()
        migrate("d8b3f6a1c940")
        after = tables()
        assert set(after.pop("online_accounts")) == {"id", "workspace_id", "user_id", "details", "created_at", "reviewed_at"}
        assert after == before
        migrate("e4a8c1f6d273", down=True)
        assert tables() == before
    finally:
        file_engine.dispose()


def test_the_accounts_points_column_leaves_every_score_as_it_was():
    from sqlalchemy import text

    file_engine, migrate = _own_database()
    try:
        migrate("d8b3f6a1c940")
        with file_engine.begin() as connection:
            connection.execute(text("INSERT INTO workspaces (id, created_at) VALUES (1, '2026-12-31 00:00:00')"))
            connection.execute(text("INSERT INTO score_snapshots (workspace_id, recorded_at, score, controls_points, risks_points, actions_points, "
                                    "network_points) VALUES (1, '2026-12-31 00:00:00', 70, 30, 20, 15, 5)"))

        def rows():
            with file_engine.connect() as connection:
                return [dict(row) for row in connection.execute(text("SELECT * FROM score_snapshots")).mappings()]

        before = rows()
        migrate("b5d2f9a7c314")
        assert rows() == [{**row, "accounts_points": None} for row in before]
        migrate("d8b3f6a1c940", down=True)
        assert rows() == before
    finally:
        file_engine.dispose()


def test_adding_helper_links_changes_no_other_table():
    from sqlalchemy import inspect

    file_engine, migrate = _own_database()
    try:
        def tables():
            look = inspect(file_engine)
            return {name: sorted(column["name"] for column in look.get_columns(name)) for name in look.get_table_names()}

        migrate("c9e4a7b2d583")
        before = tables()
        migrate("f2a6c8d1e475")
        after = tables()
        assert set(after.pop("helper_links")) == {
            "id", "workspace_id", "code_hash", "code_expires_at", "helper_user_id", "confirmed_at", "looked_at", "created_at"}
        assert after == before
        migrate("c9e4a7b2d583", down=True)
        assert tables() == before
    finally:
        file_engine.dispose()


def test_adding_guide_progress_changes_no_other_table():
    from sqlalchemy import inspect

    file_engine, migrate = _own_database()
    try:
        def tables():
            look = inspect(file_engine)
            return {name: sorted(column["name"] for column in look.get_columns(name)) for name in look.get_table_names()}

        migrate("f2a6c8d1e475")
        before = tables()
        migrate("a7d4b1e9c528")
        after = tables()
        assert set(after.pop("guide_progress")) == {
            "id", "workspace_id", "user_id", "guide", "details", "remind_on", "changed_at"}
        assert after == before
        migrate("f2a6c8d1e475", down=True)
        assert tables() == before
    finally:
        file_engine.dispose()


def test_adding_calendar_items_changes_no_other_table():
    from sqlalchemy import inspect

    file_engine, migrate = _own_database()
    try:
        def tables():
            look = inspect(file_engine)
            return {name: sorted(column["name"] for column in look.get_columns(name)) for name in look.get_table_names()}

        migrate("a7d4b1e9c528")
        before = tables()
        migrate("c4f8a2e6d139")
        after = tables()
        assert set(after.pop("calendar_items")) == {
            "id", "workspace_id", "key", "next_on", "done_on"}
        assert after == before
        migrate("a7d4b1e9c528", down=True)
        assert tables() == before
    finally:
        file_engine.dispose()


def test_adding_device_apps_changes_no_other_table():
    from sqlalchemy import inspect

    file_engine, migrate = _own_database()
    try:
        def tables():
            look = inspect(file_engine)
            return {name: sorted(column["name"] for column in look.get_columns(name)) for name in look.get_table_names()}

        migrate("c4f8a2e6d139")
        before = tables()
        migrate("e6b3d9f1a742")
        after = tables()
        assert set(after.pop("device_apps")) == {
            "id", "workspace_id", "device_id", "apps"}
        assert after == before
        migrate("c4f8a2e6d139", down=True)
        assert tables() == before
    finally:
        file_engine.dispose()


def test_adding_leavings_changes_no_other_table():
    from sqlalchemy import inspect

    file_engine, migrate = _own_database()
    try:
        def tables():
            look = inspect(file_engine)
            return {name: sorted(column["name"] for column in look.get_columns(name)) for name in look.get_table_names()}

        migrate("e6b3d9f1a742")
        before = tables()
        migrate("b9e2c7a5d148")
        after = tables()
        assert set(after.pop("leavings")) == {
            "id", "workspace_id", "user_id", "details", "started_at", "finished_at"}
        assert after == before
        migrate("e6b3d9f1a742", down=True)
        assert tables() == before
    finally:
        file_engine.dispose()


def test_adding_certificate_watches_changes_no_other_table():
    from sqlalchemy import inspect

    file_engine, migrate = _own_database()
    try:
        def tables():
            look = inspect(file_engine)
            return {name: sorted(column["name"] for column in look.get_columns(name)) for name in look.get_table_names()}

        migrate("b9e2c7a5d148")
        before = tables()
        migrate("d7c1f4b8e362")
        after = tables()
        assert set(after.pop("certificate_watches")) == {
            "id", "workspace_id", "domain_id", "checked_at", "expires_at", "problem", "next_at"}
        assert after == before
        migrate("b9e2c7a5d148", down=True)
        assert tables() == before
    finally:
        file_engine.dispose()
