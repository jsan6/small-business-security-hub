"""Local account recovery, for whoever runs this copy of the API.

For when "Forgot your password?" can't help: email isn't set up, or the person
can't read theirs. Anyone who can run commands in backend/ can already read the
database, so this does not weaken security.

    python -m app.manage list-users
    python -m app.manage reset-password you@example.com
    python -m app.manage set-email old@example.com new@example.com

Backups (see app/backup.py):

    python -m app.manage backup
    python -m app.manage list-backups
    python -m app.manage restore path/to/security-hub-manual-20261218-093000.db

Migrations (see app/migration_tools.py):

    python -m app.manage test-migration      # up, down, up on a temporary copy
    python -m app.manage rehearse-encryption # try switching encryption on, on a private copy
    python -m app.manage apply-migrations    # stop the site first; backs up, asks, upgrades
    python -m app.manage undo-encryption     # only to go back to the code from before encryption

The key that encrypts sensitive data (see app/data_key.py and app/key_change.py):

    python -m app.manage key copy     # to the clipboard, to save in your password manager
    python -m app.manage key check    # paste your saved copy; shows only its fingerprint
    python -m app.manage key rotate   # change the key: explains each step, and can be run again
    python -m app.manage key lost     # the key is gone for good: go on without it
    python -m app.manage key found    # paste a saved key to put it back

The server's admin (sees totals across workspaces, never their records):

    python -m app.manage make-admin you@example.com
    python -m app.manage remove-admin you@example.com

Deleting a workspace, for example when someone asks by email (see app/deletion.py):

    python -m app.manage delete-workspace owner@example.com

Weekly email summaries (see app/email_summaries.py; set up with EMAIL_MODE etc.):

    python -m app.manage set-email-login           # asks for your provider's settings; keeps them in a private file
    python -m app.manage forget-email-login        # delete that file: emails are caught here again
    python -m app.manage show-emails               # the ones that were caught, not sent
    python -m app.manage send-summaries --dry-run
    python -m app.manage send-summaries
    python -m app.manage test-email you@example.com
"""

import argparse
import getpass
import sys
from pathlib import Path

from sqlalchemy import select

from . import backup, db_lock, email_codes, key_commands, migration_tools, models, pwned_passwords, swap, switch_on, two_step
from .audit import cli_audit
from .tenancy import server_wide, unscoped, use_workspace
from .database import SessionLocal
from .security import (
    delete_user_sessions,
    hash_password,
    normalize_email,
    password_problem,
    plain_email,
)


def list_users() -> int:
    with SessionLocal() as db, unscoped(db):  # whoever runs the server sees every account
        users = db.scalars(select(models.User).order_by(models.User.workspace_id, models.User.id)).all()

        if not users:
            print("No accounts yet. Open the app to create the first one.")
            return 0

        for user in users:
            state = "active" if user.is_active else "deactivated"
            admin = ", server admin" if user.is_admin else ""
            print(f"{user.email}  ({user.name}, {user.role}{admin}, {state}, workspace {user.workspace_id})")

    return 0


def reset_password(email: str) -> int:
    email = normalize_email(email)

    with SessionLocal() as db:
        with unscoped(db):
            user = db.scalar(select(models.User).where(models.User.email == email))

        if user is None:
            print(f"No account with email {email}. Run list-users to see accounts.")
            return 1

        use_workspace(db, user.workspace_id)

        deactivated = not user.is_active
        if deactivated:
            print("This account is deactivated. Setting a new password also makes it active again.")

        password = getpass.getpass("New password: ")
        problem = password_problem(password, user.email)

        if problem:
            print(problem)
            return 1

        if getpass.getpass("Repeat new password: ") != password:
            print("The passwords don't match. Nothing was changed.")
            return 1

        leaked = pwned_passwords.check(password)
        if leaked == "found":
            print(pwned_passwords.BREACHED_MESSAGE + " Nothing was changed.")
            return 1
        if leaked == "unavailable":
            print(pwned_passwords.UNAVAILABLE_MESSAGE)

        user.password_hash = hash_password(password)
        user.must_change_password = False
        user.is_active = True
        delete_user_sessions(db, user.id)
        email_codes.forget(db, user.id)

        cli_audit(db).log(
            "user.password_reset",
            f'Reset the password for "{user.email}" from the command line'
            + (" and reactivated the account" if deactivated else ""),
            entity_type="user",
            entity_id=user.id,
        )

        db.commit()

    print(f"Password updated for {email}. Other sign-ins for this account were ended."
          + (" The account is active again." if deactivated else ""))
    return 0


def make_backup() -> int:
    try:
        info = backup.create_backup("manual")
    except backup.BackupError as error:
        print(error, file=sys.stderr)
        return 1

    if backup.version_problem():
        # Still worth having, but don't write to a database this code doesn't match.
        print(f"Backup saved: {info.path}")
        print("The database is older or newer than this code, so the backup isn't in its audit log.")
        return 0

    with SessionLocal() as db, server_wide(db):
        cli_audit(db).log(
            "backup.create",
            f'Created backup "{info.name}" from the command line',
            entity_type="backup",
            entity_id=info.name,
        )
        db.commit()

    print(f"Backup saved: {info.path}")
    return 0


def test_migration() -> int:
    try:
        return 0 if migration_tools.test_migration().passed else 1
    except backup.BackupError as error:
        print(error, file=sys.stderr)
        return 1


def apply_migrations(skip_question: bool) -> int:
    try:
        return migration_tools.apply_migrations(ask=None if skip_question else input)
    except (backup.BackupError, db_lock.DatabaseInUse, swap.SwapRefused) as error:
        print(f"{error}\nNo migration was applied.", file=sys.stderr)
        return 1


def list_backups() -> int:
    try:
        backups = backup.list_backups()
        directory = backup.backup_dir()
    except backup.BackupError as error:
        print(error, file=sys.stderr)
        return 1

    if not backups:
        print(f"No backups yet in {directory}")
        return 0

    print(f"Backups in {directory} (newest first):")
    for info in backups:
        size = f"{info.size_bytes / 1024:,.0f} KB"
        note = "  made before encryption" if backup.before_encryption(info.path) else ""
        print(f"  {info.name}  {info.kind:<11}  {size:>10}{note}")
    return 0


def restore(file: str, assume_yes: bool) -> int:
    source = Path(file).expanduser()
    if not source.is_file():
        print(f"No such file: {source}", file=sys.stderr)
        return 1

    if not assume_yes:
        print(
            "This replaces ALL data in Security Hub with the backup, and signs everyone out.\n"
            "The current data is backed up first."
        )
        if input("Type RESTORE to continue: ").strip() != "RESTORE":
            print("Nothing changed.")
            return 1

    if backup.before_encryption(source):
        print("This backup was made before encryption. Your restored data will be encrypted. The backup file itself won't be.")
    try:
        safety = backup.restore_backup(source)
    except backup.BackupError as error:
        print(error, file=sys.stderr)
        return 1

    if safety is None:
        replaced = ("There was no database, so nothing was replaced.",) * 2
    elif safety.kind == "damaged":
        replaced = (f"The database was damaged. Its file is kept as {safety.path}", "The database was damaged.")
    else:
        replaced = (f"The previous data was saved as {safety.path}", f'The data it replaced was saved as "{safety.name}".')
    with SessionLocal() as db, server_wide(db):
        cli_audit(db).log(
            "backup.restore",
            f'Restored all data from backup "{source.name}" on the command line. {replaced[1]} Everyone was signed out.',
            entity_type="backup",
            entity_id=safety.name if safety else None,
        )
        db.commit()

    print(f"Restored {source.name}. {replaced[0]}")
    return 0


def rehearse_encryption() -> int:
    from . import rehearsal

    try:
        return rehearsal.rehearse()
    except backup.BackupError as error:
        print(f"{error}\nNothing was rehearsed.", file=sys.stderr)
        return 1


def undo_encryption() -> int:
    try:
        return switch_on.undo()
    except (backup.BackupError, db_lock.DatabaseInUse, swap.SwapRefused) as error:
        print(f"{error}\nEncryption wasn't undone.", file=sys.stderr)
        return 1


def disable_two_step(email: str) -> int:
    """For someone who lost their phone and their recovery codes, when no other owner can help."""
    email = normalize_email(email)
    with SessionLocal() as db:
        with unscoped(db):
            user = db.scalar(select(models.User).where(models.User.email == email))
        if user is None:
            print(f"No account with email {email}. Run list-users to see accounts.")
            return 1
        if not two_step.enabled(user):
            print(f"Two-step sign-in is already off for {email}. Nothing changed.")
            return 0

        use_workspace(db, user.workspace_id)
        two_step.turn_off(db, user)
        delete_user_sessions(db, user.id)
        cli_audit(db).log(
            "user.two_step_off",
            f'Turned off two-step sign-in for "{user.email}" from the command line and ended their sessions',
            entity_type="user",
            entity_id=user.id,
        )
        db.commit()

    print(f"Two-step sign-in is off for {email}. They can sign in with their password and turn it on again.")
    return 0


def set_email(email: str, new_email: str) -> int:
    """For someone whose address was changed by somebody else, or who can't use the old one or their password."""
    email, new_email = normalize_email(email), normalize_email(new_email)
    if not plain_email(new_email):
        print(f"{new_email} isn't an email address that can be used. Nothing changed.")
        return 1
    with SessionLocal() as db:
        with unscoped(db):
            user = db.scalar(select(models.User).where(models.User.email == email))
            taken = db.scalar(select(models.User.id).where(models.User.email == new_email))
        if user is None:
            print(f"No account with email {email}. Run list-users to see accounts.")
            return 1
        if taken is not None:
            print(f"{email} already uses that address. Nothing changed." if taken == user.id
                  else f"Another account already uses {new_email}. Nothing changed.")
            return 1

        use_workspace(db, user.workspace_id)
        user.email = new_email
        user.email_confirmed_at = None  # nobody has shown that it's theirs yet
        user.email_confirmed_locally = False
        delete_user_sessions(db, user.id)
        email_codes.forget(db, user.id, everything=True)
        cli_audit(db).log(
            "user.email_changed",
            f"Changed the email address from {email} to {new_email} from the command line and ended their sessions",
            entity_type="user", entity_id=user.id,
        )
        db.commit()

    print(f"Changed. They sign in with {new_email} now, with the same password, and are signed out everywhere.\n"
          "They should confirm the new address on their Account page.\n"
          f"If someone else changed it before, that person knows the password. Run: reset-password {new_email}")
    return 0


def set_admin(email: str, admin: bool) -> int:
    """Grant or remove the server admin flag. The only way to change it."""
    email = normalize_email(email)
    with SessionLocal() as db:
        with unscoped(db):
            user = db.scalar(select(models.User).where(models.User.email == email))
        if user is None:
            print(f"No account with email {email}. Run list-users to see accounts.")
            return 1
        if user.is_admin == admin:
            print(f"{email} {'is already' if admin else 'is not'} an admin. Nothing changed.")
            return 0

        use_workspace(db, user.workspace_id)
        user.is_admin = admin
        cli_audit(db).log(
            "user.admin_granted" if admin else "user.admin_removed",
            f'{"Made" if admin else "Removed"} "{user.email}" {"the" if admin else "as"} server admin from the command line',
            entity_type="user",
            entity_id=user.id,
            changes={"is_admin": [not admin, admin]},
        )
        db.commit()

    if admin:
        print(f"{email} is now an admin. They'll see Admin in the menu after reloading the page.")
    else:
        print(f"{email} is no longer an admin.")
    return 0


def send_summaries(dry_run: bool) -> int:
    from . import email_sender, email_summaries

    problem = email_sender.status()["problem"]
    if problem and not dry_run:
        print(problem, file=sys.stderr)
        return 1
    if dry_run:
        rows = email_summaries.plan()
        if not rows:
            print("Nobody has the weekly summary turned on.")
        for email, what in rows:
            print(f"  {email}: {what}")
        if problem:
            print(f"Note: nothing can be sent yet. {problem}")
        return 0
    totals = email_summaries.send_due()
    print(f"Sent {totals['sent']}, quiet {totals['quiet']}, failed {totals['failed']}, not due {totals['not_due']}.")
    return 1 if totals["failed"] else 0


def set_email_login() -> int:
    """Asks for everything, checks it, and saves it. The password is never shown, and nothing is sent."""
    from . import email_login, email_sender

    if email_sender.tenancy.hosted():
        print("A shared server's email login goes in its provider's secret settings, not in a file (see docs/deploy.md).", file=sys.stderr)
        return 1
    if not sys.stdin.isatty():  # otherwise getpass would show what's typed
        print("Run this in a terminal, so that the password can be typed without showing it.", file=sys.stderr)
        return 1

    def ask(question: str, usual: str) -> str:
        return input(f"{question} [{usual}]: ").strip() or usual

    print("Press Return to accept what's in brackets.")
    values = {
        "SMTP_HOST": ask("Mail server", "smtp.resend.com"), "SMTP_PORT": ask("Port", "465"),
        "SMTP_SECURITY": ask("Security (ssl or starttls)", "ssl"), "SMTP_USERNAME": ask("User name", "resend"),
        "SMTP_FROM": ask("Sent from", "Security Hub <onboarding@resend.dev>"),
        "SECURITY_HUB_URL": ask("Address you open Security Hub at", "http://localhost:8000"),
    }
    values["SMTP_PASSWORD"] = getpass.getpass("Password or API key (it doesn't show while you paste): ").strip()
    if not values["SMTP_PASSWORD"]:
        print("No password was entered. Nothing was saved.")
        return 1
    try:
        email_sender.smtp_settings(values)
        email_login.save(values)
    except (email_sender.EmailNotConfigured, email_login.EmailLoginError) as error:
        print(f"{error} Nothing was saved.", file=sys.stderr)
        return 1
    print(f"Saved in {email_login.path()}. Only your account can read it. Nothing was sent.")
    if email_sender._env("EMAIL_MODE"):
        print("NOTE: EMAIL_MODE is set here, so this file isn't used until you unset it.")
    print("From now on, Security Hub really sends email. To go back to catching it: python -m app.manage forget-email-login")
    return 0


def forget_email_login() -> int:
    from . import email_login

    if email_login.forget():
        print("Deleted the email login from this computer. Also delete its key at your email provider, if you won't use it again.")
    else:
        print("There's no email login on this computer. Nothing was changed.")
    return 0


def show_emails() -> int:
    from . import caught_emails

    found = caught_emails.caught()
    if not found:
        print("No emails were caught in the last hour.")
        return 0
    for message in found:
        print("-" * 60)
        print(caught_emails.as_text(message))
    print("-" * 60)
    print(f"{len(found)} caught in the last hour, newest last. None of them was sent. They're deleted after an hour.")
    return 0


def test_email(email: str) -> int:
    from datetime import datetime, timezone

    from . import email_sender, email_summaries

    try:
        caught = email_sender.settings().mode == "catch"
    except email_sender.EmailNotConfigured as error:
        print(error, file=sys.stderr)
        return 1
    email = normalize_email(email)
    with SessionLocal() as db:
        with unscoped(db):
            user = db.scalar(select(models.User).where(models.User.email == email))
        if user is None or not user.is_active:
            print(f"No active account with email {email}. Run list-users to see accounts.")
            return 1
        use_workspace(db, user.workspace_id)
        pref = email_summaries.preference(db, user)
        result = email_summaries.send_one(db, user, pref, datetime.now(timezone.utc), cli_audit(db), force=True)
        if result == "failed":
            print("The mail server didn't accept the email. Check the server log and your SMTP settings.", file=sys.stderr)
            return 1
    print(f"Caught a test summary for {email}. It wasn't sent. See it: python -m app.manage show-emails" if caught
          else f"Sent a test summary to {email}.")
    return 0


def delete_workspace(email: str) -> int:
    """Delete the workspace this account belongs to, with every account in it."""
    from . import deletion

    email = normalize_email(email)
    with SessionLocal() as db:
        with unscoped(db):
            user = db.scalar(select(models.User).where(models.User.email == email))
        if user is None:
            print(f"No account with email {email}. Run list-users to see accounts.")
            return 1

        workspace_id = user.workspace_id
        use_workspace(db, workspace_id)
        name = deletion.confirm_name(db)
        found = deletion.summary(db, workspace_id)
        print(f'Workspace "{name}" (number {workspace_id}) will be deleted for good, with:')
        for member in found["members"]:
            print(f"  account  {member['email']} ({member['role']})")
        for item in found["counts"]:
            if item["count"]:
                print(f"  {item['count']:>7}  {item['label']}")
        print("Existing backups still hold it until they're replaced.")
        if input(f'Type the workspace name ("{name}") to delete it: ').strip() != name:
            print("The name didn't match. Nothing was deleted.")
            return 1

        deletion.delete_workspace(db, workspace_id, method="command line")
        db.commit()

    print(f'Deleted workspace "{name}".')
    return 0


# These work whatever version the database is at: they're how it's saved, put
# back or upgraded, or they only use the key's file. Everything else is refused
# on a database that's older or newer than this code, including any new command.
# "key found" and "key lost" are how to have a key before the update that needs
# one. On such a database they only touch the key's file, never the database.
ANY_VERSION = {"backup", "list-backups", "restore", "test-migration", "apply-migrations",
               "key copy", "key check", "key found", "key lost", "key for-server", "rehearse-encryption", "show-emails",
               "set-email-login", "forget-email-login"}


def _key_version(text: str) -> int:
    if not text.isascii() or not text.isdigit() or not 1 <= int(text) <= 999_999:
        raise argparse.ArgumentTypeError("must be a whole number from 1 to 999999")
    return int(text)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.manage")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("list-users", help="Show all accounts")

    reset = commands.add_parser(
        "reset-password",
        help="Set a new password for an account (also reactivates it)",
    )
    reset.add_argument("email")

    commands.add_parser("backup", help="Save a backup of all data now")
    commands.add_parser("list-backups", help="Show saved backups")

    restore_parser = commands.add_parser(
        "restore",
        help="Replace all data with a backup (the current data is backed up first)",
    )
    restore_parser.add_argument("file")
    restore_parser.add_argument("--yes", action="store_true", help="Don't ask for confirmation")

    commands.add_parser("test-migration", help="Try the newest migration on a temporary copy of the database")
    apply_parser = commands.add_parser(
        "apply-migrations", help="Back up the database, then upgrade it to the newest version (stop the site first)",
    )
    apply_parser.add_argument("--yes", action="store_true", help="Don't ask for confirmation")

    commands.add_parser(
        "rehearse-encryption", help="Try switching encryption on, on a private copy. Never changes the real database",
    )
    commands.add_parser(
        "undo-encryption", help="Store everything readable again, to go back to the code from before encryption",
    )

    key = commands.add_parser("key", help="The data key: save, check, change, or put back a copy")
    key_actions = key.add_subparsers(dest="key_command", required=True)
    for name, what in (("copy", "Put the key on the clipboard, without showing it"), ("check", "Check that your saved copy is right")):
        key_actions.add_parser(name, help=what).add_argument("--new", action="store_true", help="The new key, while changing it")
    key_actions.add_parser("rotate", help="Change the key. Everything stays readable")
    key_actions.add_parser("lost", help="Go on without a key that's gone for good. Deletes nothing")
    key_actions.add_parser("found", help="Put a saved key back, and read what needed it again")

    for_server = key_actions.add_parser("for-server", help="Make a key for a shared server, and hand it to your password manager")
    for_server.add_argument("--version", type=_key_version, default=1, help="Higher than the one in use, to change a server's key")

    make_admin = commands.add_parser("make-admin", help="Make an account the server's admin")
    make_admin.add_argument("email")
    remove_admin = commands.add_parser("remove-admin", help="Remove an account's admin access")
    remove_admin.add_argument("email")

    two_step_off = commands.add_parser(
        "disable-two-step", help="Turn off two-step sign-in for an account that lost its phone and recovery codes",
    )
    two_step_off.add_argument("email")

    delete_parser = commands.add_parser(
        "delete-workspace", help="Delete the workspace an account belongs to, with all its accounts and data",
    )
    delete_parser.add_argument("email", help="Any account in the workspace")

    new_address = commands.add_parser("set-email", help="Change the email address someone signs in with")
    new_address.add_argument("email", help="the address the account has now")
    new_address.add_argument("new_email", help="the address it should have")
    commands.add_parser("set-email-login", help="Set up real email on this computer: asks, and saves it in a private file")
    commands.add_parser("forget-email-login", help="Delete that file, so emails are caught on this computer again")
    commands.add_parser("show-emails", help="Show the emails that were caught on this computer instead of being sent")
    summaries = commands.add_parser("send-summaries", help="Send the weekly email summaries that are due now")
    summaries.add_argument("--dry-run", action="store_true", help="Only show who would get one")
    test = commands.add_parser("test-email", help="Send a test summary to one account's own address")
    test.add_argument("email")
    return parser


def main(argv: list[str] | None = None) -> int:
    if key_commands.refuse_typed_key(sys.argv[1:] if argv is None else argv):
        return 2
    args = _parser().parse_args(argv)

    name = f"key {args.key_command}" if args.command == "key" else args.command
    if name not in ANY_VERSION and (problem := backup.version_problem()):
        print(problem, file=sys.stderr)
        return 1

    if args.command == "list-users":
        return list_users()
    if args.command == "backup":
        return make_backup()
    if args.command == "list-backups":
        return list_backups()
    if args.command == "restore":
        return restore(args.file, args.yes)
    if args.command == "test-migration":
        return test_migration()
    if args.command == "apply-migrations":
        return apply_migrations(args.yes)
    if args.command == "rehearse-encryption":
        return rehearse_encryption()
    if args.command == "undo-encryption":
        return undo_encryption()
    if args.command == "key":
        if args.key_command in ("copy", "check"):
            return getattr(key_commands, args.key_command)(args.new)
        if args.key_command == "for-server":
            return key_commands.for_server(args.version)
        return {"rotate": key_commands.rotate, "lost": key_commands.lost, "found": key_commands.found}[args.key_command]()
    if args.command in ("make-admin", "remove-admin"):
        return set_admin(args.email, args.command == "make-admin")
    if args.command == "delete-workspace":
        return delete_workspace(args.email)
    if args.command == "disable-two-step":
        return disable_two_step(args.email)
    if args.command == "set-email":
        return set_email(args.email, args.new_email)
    if args.command == "set-email-login":
        return set_email_login()
    if args.command == "forget-email-login":
        return forget_email_login()
    if args.command == "show-emails":
        return show_emails()
    if args.command == "send-summaries":
        return send_summaries(args.dry_run)
    if args.command == "test-email":
        return test_email(args.email)

    return reset_password(args.email)


if __name__ == "__main__":
    sys.exit(main())
