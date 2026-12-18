"""Local account recovery, for whoever runs this copy of the API.

There is no email-based "forgot password", because many installs have no mail
server. Anyone who can run commands in backend/ can already read the
database, so this does not weaken security.

    python -m app.manage list-users
    python -m app.manage reset-password you@example.com
"""

import argparse
import getpass
import sys

from sqlalchemy import select

from . import models
from .audit import cli_audit
from .database import SessionLocal
from .security import (
    delete_user_sessions,
    hash_password,
    normalize_email,
    password_problem,
)


def list_users() -> int:
    with SessionLocal() as db:
        users = db.scalars(select(models.User).order_by(models.User.id)).all()

        if not users:
            print("No accounts yet. Open the app to create the first one.")
            return 0

        for user in users:
            state = "active" if user.is_active else "deactivated"
            print(f"{user.email}  ({user.name}, {user.role}, {state})")

    return 0


def reset_password(email: str) -> int:
    email = normalize_email(email)

    with SessionLocal() as db:
        user = db.scalar(select(models.User).where(models.User.email == email))

        if user is None:
            print(f"No account with email {email}. Run list-users to see accounts.")
            return 1

        password = getpass.getpass("New password: ")
        problem = password_problem(password, user.email)

        if problem:
            print(problem)
            return 1

        if getpass.getpass("Repeat new password: ") != password:
            print("The passwords don't match. Nothing was changed.")
            return 1

        user.password_hash = hash_password(password)
        user.must_change_password = False
        user.is_active = True
        delete_user_sessions(db, user.id)

        cli_audit(db).log(
            "user.password_reset",
            f'Reset the password for "{user.email}" from the command line',
            entity_type="user",
            entity_id=user.id,
        )

        db.commit()

    print(f"Password updated for {email}. Other sign-ins for this account were ended.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.manage")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("list-users", help="Show all accounts")

    reset = commands.add_parser(
        "reset-password",
        help="Set a new password for an account (also reactivates it)",
    )
    reset.add_argument("email")

    args = parser.parse_args(argv)

    if args.command == "list-users":
        return list_users()

    return reset_password(args.email)


if __name__ == "__main__":
    sys.exit(main())
