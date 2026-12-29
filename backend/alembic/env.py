from logging.config import fileConfig

from alembic import context

from app import migration_guard, postgresql
from app import models  # noqa: F401  (registers all tables on Base.metadata)
from app.database import Base, engine

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Emit SQL to stdout instead of running it (alembic upgrade --sql)."""
    context.configure(
        url=str(engine.url),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=engine.dialect.name == "sqlite",
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations against the database in DATABASE_URL."""
    # Tests pass their own connection so migrations run on the test database.
    connection = config.attributes.get("connection")

    if connection is not None:
        _run(connection)
        return

    with engine.connect() as connection:
        _run(connection)


def _run(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        # SQLite cannot ALTER most column properties in place; batch mode
        # rebuilds the table instead.
        render_as_batch=connection.dialect.name == "sqlite",
        compare_type=True,
    )
    # Before anything runs: no bare upgrade or downgrade of the real database.
    migration_guard.check(
        connection, context.get_context(), config, context.get_x_argument(as_dictionary=True)
    )

    on_postgresql = connection.dialect.name == "postgresql"
    with context.begin_transaction():
        if on_postgresql:
            postgresql.wait_for_other_upgrades(connection)
        context.run_migrations()
        if on_postgresql:
            postgresql.advance_ids(connection)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
