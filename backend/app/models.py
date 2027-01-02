
from datetime import date, datetime, timezone

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, false, inspect, true
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.types import TypeDecorator
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, object_session

from .database import Base
from .sealing import open_changes, register as _register_sealing, sealed_property


def utc_now():
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    """The same moment in UTC. A time with no time zone is already UTC."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class UTCDateTime(TypeDecorator):
    """A timezone-aware UTC datetime on every database.

    SQLite drops the timezone when storing, so values would come back naive
    and the API would send times without a "Z" that browsers read as local
    time. PostgreSQL returns them in the server's time zone. This stores UTC
    and always returns aware UTC datetimes.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        value = _as_utc(value)
        return value.replace(tzinfo=None) if dialect.name == "sqlite" else value

    def process_result_value(self, value, dialect):
        return None if value is None else _as_utc(value)


class Id(TypeDecorator):
    """A row's id. PostgreSQL ids stop at 2,147,483,647, and it refuses to even
    look for a bigger one. No row can have it, so look for nothing instead, and
    the route answers "not found". Foreign keys to an id use this type too.
    """

    impl = Integer
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return value if value is None or -(2**31) <= value < 2**31 else None


class Workspace(Base):
    """One customer: a person, household, business or team, with its own data.

    Everything a customer enters or that their devices send belongs to exactly
    one workspace (see WorkspaceScoped). Its name and checklist live in its
    WorkspaceSettings row.
    """

    __tablename__ = "workspaces"

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)


def _workspace_fk(table: str) -> ForeignKey:
    # Named, so migrations can add and drop it on SQLite.
    return ForeignKey("workspaces.id", ondelete="CASCADE", name=f"fk_{table}_workspace_id")


class WorkspaceScoped:
    """A row that belongs to one workspace.

    app/tenancy.py adds "workspace_id = the current workspace" to every query
    on these tables and stamps it on every new row, so a route can't see or
    change another workspace's data even if it forgets to filter.
    """

    @declared_attr
    def workspace_id(cls) -> Mapped[int]:
        return mapped_column(_workspace_fk(cls.__tablename__), index=True, nullable=False)


class Asset(WorkspaceScoped, Base):
    __tablename__ = "assets"

    id: Mapped[int] = mapped_column(
        Id, primary_key=True, index=True
    )

    name: Mapped[str] = mapped_column(
        String(160), nullable=False
    )

    asset_type: Mapped[str] = mapped_column(
        String(80), nullable=False
    )

    manufacturer: Mapped[str | None] = mapped_column(
        String(120), nullable=True
    )

    model: Mapped[str | None] = mapped_column(
        String(120), nullable=True
    )

    operating_system: Mapped[str | None] = mapped_column(
        String(120), nullable=True
    )

    os_version: Mapped[str | None] = mapped_column(
        String(80), nullable=True
    )

    owner: Mapped[str | None] = mapped_column(
        String(160), nullable=True
    )

    criticality: Mapped[str] = mapped_column(
        String(20), default="medium", nullable=False
    )

    status: Mapped[str] = mapped_column(
        String(30), default="active", nullable=False
    )

    notes: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        default=utc_now,
        nullable=False
    )

    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        default=utc_now,
        onupdate=utc_now,
        nullable=False
    )


class ControlAssessment(WorkspaceScoped, Base):
    __tablename__ = "control_assessments"

    id: Mapped[int] = mapped_column(
        Id, primary_key=True, index=True
    )

    control_key: Mapped[str] = mapped_column(
        String(40), index=True, nullable=False
    )

    title: Mapped[str] = mapped_column(
        String(200), nullable=False
    )

    status: Mapped[str] = mapped_column(
        String(30), default="not_assessed", nullable=False
    )

    evidence_status: Mapped[str] = mapped_column(
        String(30), default="not_provided", nullable=False
    )

    notes: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )

    assessed_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utc_now
    )


class Risk(WorkspaceScoped, Base):
    __tablename__ = "risks"

    id: Mapped[int] = mapped_column(
        Id, primary_key=True, index=True
    )

    title: Mapped[str] = mapped_column(
        String(200), nullable=False
    )

    description: Mapped[str] = mapped_column(
        Text, nullable=False
    )

    likelihood: Mapped[str] = mapped_column(
        String(20), default="medium", nullable=False
    )

    impact: Mapped[str] = mapped_column(
        String(20), default="medium", nullable=False
    )

    status: Mapped[str] = mapped_column(
        String(30), default="open", nullable=False
    )

    action: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utc_now
    )

    # When any field last changed; drives "days since updated" on the Overview.
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utc_now, onupdate=utc_now, nullable=False
    )


class RemediationAction(WorkspaceScoped, Base):
    __tablename__ = "remediation_actions"

    id: Mapped[int] = mapped_column(
        Id, primary_key=True, index=True
    )

    title: Mapped[str] = mapped_column(
        String(200), nullable=False
    )

    description: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )

    owner: Mapped[str | None] = mapped_column(
        String(160), nullable=True
    )

    due_date: Mapped[date | None] = mapped_column(
        Date, nullable=True
    )

    priority: Mapped[str] = mapped_column(
        String(20), default="medium", nullable=False
    )

    status: Mapped[str] = mapped_column(
        String(30), default="todo", nullable=False
    )

    # Optional links to what this action addresses. The API clears risk_id
    # when a risk is deleted itself, so the audit log can say how many.
    risk_id: Mapped[int | None] = mapped_column(
        ForeignKey("risks.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    control_key: Mapped[str | None] = mapped_column(
        String(40), index=True, nullable=True
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utc_now
    )

    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utc_now, onupdate=utc_now
    )


class User(WorkspaceScoped, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(
        Id, primary_key=True, index=True
    )

    # Stored trimmed and lower-cased; used to sign in.
    email: Mapped[str] = mapped_column(
        String(254), unique=True, index=True, nullable=False
    )

    name: Mapped[str] = mapped_column(
        String(120), nullable=False
    )

    # Argon2id hash; the password itself is never stored.
    password_hash: Mapped[str] = mapped_column(
        String(255), nullable=False
    )

    # The role is within the user's workspace (workspace_id).
    # "owner" can manage users; "member" can use everything else; "viewer" sees what a
    # member sees and changes none of it (auth.VIEWER_MAY_CHANGE).
    role: Mapped[str] = mapped_column(
        String(20), default="member", nullable=False
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )

    # Set for accounts created or reset by an owner with a temporary password.
    must_change_password: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )

    # Server-wide admin (whoever runs this Security Hub), separate from
    # workspace roles. Granted only with `python -m app.manage make-admin`.
    # It opens the /admin pages, which show totals across workspaces and
    # never another workspace's records; it gives no access to them.
    is_admin: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )

    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utc_now
    )

    last_login_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), nullable=True
    )

    # Two-step sign-in (see two_step.py). Off while two_step_enabled_at is
    # empty. The secret is the base32 key the person's authenticator app
    # holds. PLAIN TEXT until encryption is switched on (sealing.py): don't
    # deploy before then (docs/deploy.md). Never sent anywhere after setup,
    # never exported. 512 leaves room for the encrypted value.
    two_step_secret_stored: Mapped[str | None] = mapped_column(
        "two_step_secret", String(512), nullable=True
    )
    two_step_secret = sealed_property("two_step_secret")

    two_step_enabled_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), nullable=True
    )

    # The 30-second time step of the last code accepted, so a code can't be
    # used twice.
    two_step_last_step: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )

    # When a setup that isn't finished yet made its secret. Within 15 minutes,
    # starting again shows the same key; after that the hourly job clears it.
    # Empty once two-step is on, or when no setup is pending.
    two_step_started_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), nullable=True
    )

    # When this person typed in a code sent to `email`. Empty means not confirmed.
    # Ask email_codes.confirmed(), not this.
    email_confirmed_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), nullable=True
    )

    # That code was caught on this computer instead of sent, so it only counts
    # while emails are still caught.
    email_confirmed_locally: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )

    @property
    def email_proven(self) -> bool:
        """Confirmed with a code that was really sent there."""
        return self.email_confirmed_at is not None and not self.email_confirmed_locally


class EmailCode(Base):
    """A code sent by email that was asked for (see email_codes.py). Deleted within about an hour of running out."""

    __tablename__ = "email_codes"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    # "confirm", "reset", "change" or "watch".
    purpose: Mapped[str] = mapped_column(String(10), nullable=False)

    # Empty if someone asked for a password reset for an email that has no account.
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True
    )

    # An HMAC made with the data key. Empty until the code is made, moments before it's sent.
    code_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # SHA-256 of a random value in the cookie of the browser that asked. Empty if it was signed in.
    browser_hash: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)

    # Where the code goes when someone is changing their email, or wants another address watched
    # for data breaches. Readable, like users.email.
    new_address: Mapped[str | None] = mapped_column(String(254), nullable=True)

    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    tries_left: Mapped[int] = mapped_column(Integer, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class RecoveryCode(Base):
    """One-time codes for signing in when the authenticator app is lost.

    Only a SHA-256 hash of each code is stored: the codes are long and
    random, so a fast hash is enough, and looking one up by its hash means
    nothing is compared character by character.
    """

    __tablename__ = "recovery_codes"

    id: Mapped[int] = mapped_column(
        Id, primary_key=True
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    code_hash: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False
    )

    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utc_now
    )

    used_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(), nullable=True
    )


class UserSession(Base):
    __tablename__ = "user_sessions"

    # SHA-256 of the session token. The token itself only lives in the
    # user's HttpOnly cookie, so a copy of the database cannot be used to
    # sign in.
    id: Mapped[str] = mapped_column(
        String(64), primary_key=True
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utc_now
    )

    expires_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False
    )

    last_seen_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utc_now
    )


class AuditEvent(WorkspaceScoped, Base):
    """Append-only record of who did what. The API never updates or deletes these."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(
        Id, primary_key=True, index=True
    )

    # Empty only for events that belong to no workspace, such as a failed
    # sign-in with an unknown email. Those are never shown in the app.
    workspace_id: Mapped[int | None] = mapped_column(
        _workspace_fk("audit_events"), index=True, nullable=True
    )

    occurred_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utc_now, index=True, nullable=False
    )

    # Who acted. The id is cleared if the account is deleted, but the email
    # snapshot stays so the history still says who it was. Both are empty for
    # actions taken from the command line, and the id is empty for failed
    # sign-ins (the email then holds the address that was tried).
    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )

    actor_email: Mapped[str | None] = mapped_column(
        String(254), nullable=True
    )

    # Dotted name such as "asset.update" or "auth.login_failed".
    action: Mapped[str] = mapped_column(
        String(60), index=True, nullable=False
    )

    entity_type: Mapped[str | None] = mapped_column(
        String(40), index=True, nullable=True
    )

    entity_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )

    summary: Mapped[str] = mapped_column(
        String(300), nullable=False
    )

    # {"field": [old, new], ...}. Never contains passwords or their hashes.
    # Read it as .changes; phone answers inside it may be encrypted (sealing.py).
    changes_stored: Mapped[dict | None] = mapped_column(
        "changes", JSON(none_as_null=True), nullable=True
    )

    @hybrid_property
    def changes(self) -> dict | None:
        if inspect(self).attrs.changes_stored.history.has_changes():
            return self.changes_stored  # just set, not saved yet
        return open_changes(object_session(self), self.action, self.changes_stored, self.id)

    @changes.inplace.setter
    def _set_changes(self, value: dict | None) -> None:
        self.changes_stored = value

    @changes.inplace.expression
    @classmethod
    def _changes_column(cls):
        return cls.changes_stored

    ip_address: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )

    user_agent: Mapped[str | None] = mapped_column(
        String(300), nullable=True
    )


class LoginEvent(WorkspaceScoped, Base):
    """One sign-in attempt, for sign-in history and new-device alerts (see login_events.py).

    Kept for 90 days. Holds only what the browser normally sends (its address
    and User-Agent, stored parsed) and a location looked up on this server.
    Never a password, and not the email typed for an account that doesn't exist.
    """

    __tablename__ = "login_events"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    # Empty only for attempts on an email with no account. Those belong to no
    # workspace and are never shown in the app.
    workspace_id: Mapped[int | None] = mapped_column(
        _workspace_fk("login_events"), index=True, nullable=True
    )

    # Removing a person removes their sign-in history with them.
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True
    )

    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, index=True, nullable=False)

    # success, wrong_password, deactivated, rate_limited or unknown_account.
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)

    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    browser: Mapped[str | None] = mapped_column(String(60), nullable=True)
    os: Mapped[str | None] = mapped_column(String(60), nullable=True)
    # phone, tablet, computer or unknown.
    device_type: Mapped[str] = mapped_column(String(20), default="unknown", nullable=False)

    # Approximate, from the IP address, when a GeoLite2 file is installed.
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    country: Mapped[str | None] = mapped_column(String(2), nullable=True)

    # A successful sign-in from a browser and system, or a country, this
    # account hadn't signed in from before.
    new_device: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class ScoreSnapshot(WorkspaceScoped, Base):
    """The security score at a point in time (see score.py).

    A row is added only when the score or one of its parts changes, so the
    history is a series of steps: each value holds until the next row.
    """

    __tablename__ = "score_snapshots"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    recorded_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utc_now, index=True, nullable=False
    )

    score: Mapped[int] = mapped_column(Integer, nullable=False)
    controls_points: Mapped[int] = mapped_column(Integer, nullable=False)
    risks_points: Mapped[int] = mapped_column(Integer, nullable=False)
    actions_points: Mapped[int] = mapped_column(Integer, nullable=False)
    # None while no device's checks count towards the score.
    devices_points: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # None while the Network page has no score.
    network_points: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # None while too few online accounts are listed.
    accounts_points: Mapped[int | None] = mapped_column(Integer, nullable=True)


class WorkspaceSettings(WorkspaceScoped, Base):
    """A workspace's settings. There is at most one row per workspace.

    profile picks the checklist and wording: "personal" for one person or a
    household, "business" for a business or team. Installs from before this
    setting existed have no row and are treated as "business".
    """

    __tablename__ = "workspace_settings"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    workspace_id: Mapped[int] = mapped_column(
        _workspace_fk("workspace_settings"), unique=True, index=True, nullable=False
    )

    profile: Mapped[str] = mapped_column(
        String(20), default="business", nullable=False
    )

    # Shown in the header and on reports, e.g. "Rivera household" or "Acme Ltd".
    name: Mapped[str | None] = mapped_column(String(120), nullable=True)

    # Two letters, such as "US". Empty: nobody said. Only used to hide advice that
    # works in one country (frontend/src/utils/country.ts).
    country: Mapped[str | None] = mapped_column(String(2), nullable=True)

    # Count how often each page is used, for the owner (see PageCount).
    count_pages: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true(), nullable=False)

    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utc_now, onupdate=utc_now, nullable=False
    )


class ReminderState(WorkspaceScoped, Base):
    """One person's choice about one reminder: dismissed, or snoozed until a date.

    Reminders themselves aren't stored; they are worked out from current data
    (see app/reminders.py). Their keys include what they're about and when, so
    a dismissed reminder comes back if the situation changes (a new due date,
    a fresh update to a risk, a new assessment).
    """

    __tablename__ = "reminder_states"
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_reminder_states_user_key"),)

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )

    key: Mapped[str] = mapped_column(String(160), nullable=False)

    dismissed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Hidden until this date (in the person's own calendar), then shown again.
    snoozed_until: Mapped[date | None] = mapped_column(Date, nullable=True)

    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utc_now, onupdate=utc_now, nullable=False
    )


class Device(WorkspaceScoped, Base):
    """A computer paired with Security Hub. Its checker sends reports with its own token.

    Only a hash of the token is stored (like sessions), so the database alone
    can't be used to send reports. Deleting the row is how a device is removed:
    its token stops working and its reports go with it.
    """

    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    # A name people recognise, e.g. "Sam's MacBook Air". Defaults to the model.
    name: Mapped[str] = mapped_column(String(120), nullable=False)

    platform: Mapped[str] = mapped_column(String(20), nullable=False)
    model: Mapped[str] = mapped_column(String(120), nullable=False)
    os_name: Mapped[str] = mapped_column(String(40), nullable=False)
    os_version: Mapped[str] = mapped_column(String(40), nullable=False)

    # SHA-256 of the device token.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)

    paired_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)

    paired_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    last_report_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class DeviceReport(WorkspaceScoped, Base):
    """One report from a device's checker, as received. The newest few are kept per device."""

    __tablename__ = "device_reports"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    device_id: Mapped[int] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"), index=True, nullable=False
    )

    received_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)

    # When the checker ran, by the device's clock.
    collected_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    checker_version: Mapped[str] = mapped_column(String(20), nullable=False)
    os_version: Mapped[str] = mapped_column(String(40), nullable=False)

    passed: Mapped[int] = mapped_column(Integer, nullable=False)
    failed: Mapped[int] = mapped_column(Integer, nullable=False)
    unknown: Mapped[int] = mapped_column(Integer, nullable=False)

    # [{id, title, status, evidence, fix}], checked against schemas.DeviceCheck.
    # Read it as .checks; the stored value may be encrypted (sealing.py).
    checks_stored: Mapped[list | str] = mapped_column("checks", JSON, nullable=False)
    checks = sealed_property("checks")


class DeviceApps(WorkspaceScoped, Base):
    """The versions of a few well-known apps on a paired Mac (see app_watch.py). One row for each Mac that sent them."""

    __tablename__ = "device_apps"

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True, unique=True, nullable=False)

    # {app: {version, since}}. Read it as .apps; the stored value is encrypted (sealing.py).
    apps_stored: Mapped[dict | str] = mapped_column("apps", JSON, nullable=False)
    apps = sealed_property("apps")


class DevicePairingCode(WorkspaceScoped, Base):
    """A one-time code an owner creates so a device can pair. Only its hash is stored."""

    __tablename__ = "device_pairing_codes"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    code_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)

    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    # Set when a device pairs with it; a used code can't be used again.
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class Invite(WorkspaceScoped, Base):
    """A one-time link an owner shares so someone can join the workspace.

    Only the token's SHA-256 hash is stored. It works once, until it expires,
    and only while the owner who made it is still an active owner.
    """

    __tablename__ = "invites"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)

    # The role the person gets when they accept: "member", "viewer" or "owner".
    role: Mapped[str] = mapped_column(String(20), default="member", nullable=False)

    # Who it's for, as the owner wrote it ("Sam from accounts"). Only a label.
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)

    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    # Set when someone accepts it; a used invite can't be used again.
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    used_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )



class Domain(WorkspaceScoped, Base):
    """A domain an owner checks (see domain_checks.py). Verified only for this workspace.

    The verification code is random per workspace and domain, and stored as
    is: it's published in the domain's DNS anyway, and the owner needs to see
    it until they've added the record.
    """

    __tablename__ = "domains"
    __table_args__ = (UniqueConstraint("workspace_id", "name", name="uq_domains_workspace_name"),)

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    # Lower-case, IDNA (xn--) form, no trailing dot.
    name: Mapped[str] = mapped_column(String(253), nullable=False)

    verification_code: Mapped[str] = mapped_column(String(64), nullable=False)

    # Set when this workspace's TXT record was found; cleared if it disappears.
    verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    added_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)


class CertificateWatch(WorkspaceScoped, Base):
    """An owner asked to keep an eye on this domain's certificate (see certificate_watch.py)."""

    __tablename__ = "certificate_watches"

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    domain_id: Mapped[int] = mapped_column(ForeignKey("domains.id", ondelete="CASCADE"), index=True, unique=True, nullable=False)

    checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    # "not_valid", "no_answer" or "refused": how the last look went wrong.
    problem: Mapped[str | None] = mapped_column(String(20), nullable=True)
    next_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class DomainScan(WorkspaceScoped, Base):
    """One check of a domain. Holds results only: never response bodies."""

    __tablename__ = "domain_scans"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    domain_id: Mapped[int] = mapped_column(
        ForeignKey("domains.id", ondelete="CASCADE"), index=True, nullable=False
    )

    run_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, index=True, nullable=False)

    # "basic" (public information only) or "verified" (also the fixed path list).
    kind: Mapped[str] = mapped_column(String(10), nullable=False)

    # 0-100, or empty when nothing could be scored.
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # [{"key", "title", "severity", "status", "detail", "fix"}, ...]
    # Read it as .results; the stored value may be encrypted (sealing.py).
    results_stored: Mapped[list | str] = mapped_column("results", JSON, nullable=False)
    results = sealed_property("results")

    certificate_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    run_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class ServerDoorCheck(WorkspaceScoped, Base):
    """Which doors are open on the server a domain points to: one row for each domain (server_doors.py)."""

    __tablename__ = "server_door_checks"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    domain_id: Mapped[int] = mapped_column(
        ForeignKey("domains.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )

    # Every check is agreed to by itself: this is the latest one.
    agreed_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # When the server was last touched: at most once an hour.
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    # {address, open, answered, should_be_open}. Read it as .results; it's stored encrypted (sealing.py).
    results_stored: Mapped[dict | str] = mapped_column("results", JSON, nullable=False)
    results = sealed_property("results")
    results_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class MobileDevice(WorkspaceScoped, Base):
    """A phone or tablet, checked by hand (see mobile_checks.py). Nothing is read from it.

    Kept apart from Device, which is a computer whose checker reports by itself:
    these results are self-reported and are always labelled that way.
    """

    __tablename__ = "mobile_devices"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    # e.g. "Sam's iPhone"
    name: Mapped[str] = mapped_column(String(120), nullable=False)

    # iphone, ipad or android
    kind: Mapped[str] = mapped_column(String(20), nullable=False)

    # Whose phone it is. They can check it; owners can do anything with it.
    owner_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )

    added_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)


class MobileCheck(WorkspaceScoped, Base):
    """One self-check of a phone or tablet: the answers given. The newest few are kept per device."""

    __tablename__ = "mobile_checks"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    mobile_device_id: Mapped[int] = mapped_column(
        ForeignKey("mobile_devices.id", ondelete="CASCADE"), index=True, nullable=False
    )

    checked_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)

    checked_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # As typed by the person, e.g. "26.2"; optional.
    os_version: Mapped[str | None] = mapped_column(String(40), nullable=True)

    # Counts: "done" passes; "not_yet" and "not_sure" both count as not done.
    done: Mapped[int] = mapped_column(Integer, nullable=False)
    not_done: Mapped[int] = mapped_column(Integer, nullable=False)

    # {check id: "done" | "not_yet" | "not_sure"}, checked against mobile_checks.CHECKS.
    # Read it as .answers; the stored value may be encrypted (sealing.py).
    answers_stored: Mapped[dict | str] = mapped_column("answers", JSON, nullable=False)
    answers = sealed_property("answers")


class BadDay(WorkspaceScoped, Base):
    """Someone's progress through "I think I got hacked" (see bad_day.py). At most one each, kept 30 days.

    Only that person may see the answers. Owners aren't shown this row, not even in the workspace's download.
    """

    __tablename__ = "bad_days"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, unique=True, nullable=False
    )

    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)
    changed_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    owner_told: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)

    # {happened, accounts, can_sign_in, in_us, marks: {step: {as, at}}}, checked against schemas.BadDaySave.
    # Read it as .answers; the stored value is encrypted (sealing.py).
    answers_stored: Mapped[dict | str] = mapped_column("answers", JSON, nullable=False)
    answers = sealed_property("answers")


class HelperLink(WorkspaceScoped, Base):
    """Someone in another home who may see this home's score and to-dos (see helpers.py).

    First only a code, then who typed it, and then an owner's yes. Ending it deletes the row.
    """

    __tablename__ = "helper_links"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    # SHA-256 of the one-time code. Empty once it's used.
    code_hash: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    code_expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    # Belongs to another workspace. Nothing is shown to them before confirmed_at.
    helper_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    looked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)


class BreachWatch(WorkspaceScoped, Base):
    """An email address someone agreed to have checked for data breaches (see breach_watch.py).

    Only that person sees it. Owners aren't shown this row, not even in the workspace's download.
    """

    __tablename__ = "breach_watches"

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)

    # {address, proven_at, breaches: [{name, title, domain, date, leaked, new}]}.
    # Read it as .details; the stored value is encrypted (sealing.py).
    details_stored: Mapped[dict | str] = mapped_column("details", JSON, nullable=False)
    details = sealed_property("details")

    # When they said yes to sending this address to Have I Been Pwned.
    agreed_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)
    # Empty until the first answer.
    checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class GuideProgress(WorkspaceScoped, Base):
    """How far someone got with a guide, like freezing their credit (see guides.py). Only that person sees it."""

    __tablename__ = "guide_progress"
    __table_args__ = (UniqueConstraint("user_id", "guide", name="uq_guide_progress_user_guide"),)

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    guide: Mapped[str] = mapped_column(String(40), nullable=False)

    # {done: {step: day}}. Read it as .details; the stored value is encrypted (sealing.py).
    details_stored: Mapped[dict | str] = mapped_column("details", JSON, nullable=False)
    details = sealed_property("details")

    # When they asked to be reminded.
    remind_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    changed_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)


class CalendarItem(WorkspaceScoped, Base):
    """When something on the security calendar is next (see calendar_api.py). No rows: the calendar is off."""

    __tablename__ = "calendar_items"
    __table_args__ = (UniqueConstraint("workspace_id", "key", name="uq_calendar_items_workspace_key"),)

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    key: Mapped[str] = mapped_column(String(20), nullable=False)
    next_on: Mapped[date] = mapped_column(Date, nullable=False)
    done_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class Leaving(WorkspaceScoped, Base):
    """What to take back from someone who leaves the business (see leaving.py)."""

    __tablename__ = "leavings"

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    # Their account here, if they have one.
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True)

    # {name, had_sign_in, steps: {step: {state, on}}}. Read it as .details; the stored value is encrypted (sealing.py).
    details_stored: Mapped[dict | str] = mapped_column("details", JSON, nullable=False)
    details = sealed_property("details")

    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class OnlineAccount(WorkspaceScoped, Base):
    """An online account someone wants to keep an eye on (see online_accounts.py). Never its password or codes."""

    __tablename__ = "online_accounts"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    # Whose it is, if that's someone who signs in here.
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True)

    # {kind, name, sign_in, importance, two_step, recovery, codes_saved}, checked against online_accounts.OnlineAccountAdd.
    # Read it as .details; the stored value is encrypted (sealing.py).
    details_stored: Mapped[dict | str] = mapped_column("details", JSON, nullable=False)
    details = sealed_property("details")

    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)
    reviewed_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)


class EmailPreference(WorkspaceScoped, Base):
    """One person's weekly email summary setting (see email_summaries.py). Off until they turn it on."""

    __tablename__ = "email_preferences"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )

    weekly_summary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # IANA name from their browser, e.g. "America/New_York". Summaries go out
    # on Monday after 8:00 there.
    time_zone: Mapped[str] = mapped_column(String(64), default="UTC", nullable=False)

    # The ISO week last dealt with ("2026-W52"), sent or quiet, so a week is
    # never sent twice, even after a restart.
    last_week: Mapped[str | None] = mapped_column(String(10), nullable=True)
    last_sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    # The most recent failure, shown to the person; cleared by the next success.
    last_error: Mapped[str | None] = mapped_column(String(200), nullable=True)
    last_error_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    # SHA-256 of the unsubscribe secret in each of the most recent emails,
    # newest first, so links in recent emails keep working. Never the secrets.
    unsubscribe_hashes: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), default=utc_now, onupdate=utc_now, nullable=False
    )


class NetworkHome(WorkspaceScoped, Base):
    """That someone agreed to scan their home (or office) network, and their answers about it.

    At most one row per workspace. No row, or no agreed_at: nothing is ever scanned.
    """

    __tablename__ = "network_homes"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    workspace_id: Mapped[int] = mapped_column(
        _workspace_fk("network_homes"), unique=True, index=True, nullable=False
    )

    agreed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    agreed_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # The Mac that scans. The others may be ready, but are never asked.
    device_id: Mapped[int | None] = mapped_column(
        ForeignKey("devices.id", ondelete="SET NULL"), index=True, nullable=True
    )

    # When the first scan finished. What's found within a day of it is the starting list.
    first_scan_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    # When a scan was last asked for by a person: at most one every five minutes.
    asked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    # {router, extenders, guest, count, types}, checked against schemas.NetworkAnswers.
    answers: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    answered_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class NetworkMac(WorkspaceScoped, Base):
    """A paired Mac where someone turned on network scanning, and what it last said."""

    __tablename__ = "network_macs"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    device_id: Mapped[int] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )

    checked_in_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    # One word: "home", "not_home", "vpn"... Never where it is.
    state: Mapped[str] = mapped_column(String(20), nullable=False)
    checker_version: Mapped[str] = mapped_column(String(20), nullable=False)

    # Tell it to stop, and to forget the network, the next time it asks.
    stop: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class NetworkScan(WorkspaceScoped, Base):
    """One scan: asked for, running, done, or why it didn't happen. The newest are kept."""

    __tablename__ = "network_scans"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    device_id: Mapped[int | None] = mapped_column(
        ForeignKey("devices.id", ondelete="SET NULL"), index=True, nullable=True
    )

    asked_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)
    # Empty: a scan by itself, every few hours.
    asked_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # The person just said "This is my home network" (counts for ten minutes).
    this_is_home: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # waiting, running, done or problem
    state: Mapped[str] = mapped_column(String(10), default="waiting", nullable=False)
    problem: Mapped[str | None] = mapped_column(String(20), nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    found: Mapped[int | None] = mapped_column(Integer, nullable=True)
    new: Mapped[int | None] = mapped_column(Integer, nullable=True)


class NetworkPerson(WorkspaceScoped, Base):
    """A simple name to give devices to ("Kids", "Guests"), or a member of the workspace."""

    __tablename__ = "network_people"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    # Read it as .name; it's stored encrypted (sealing.py).
    name_stored: Mapped[str] = mapped_column("name", JSON, nullable=False)
    name = sealed_property("name")


class NetworkDevice(WorkspaceScoped, Base):
    """Something seen on the home network. Its address, names and announcements are encrypted.

    Only the first and last time it was seen are kept: when it comes and goes
    would show who's at home.
    """

    __tablename__ = "network_devices"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    # {name, hardware, through, addresses, names, services, details, ipv6, also}: what the scan
    # found, and the name you gave it (network.py).
    # Read it as .seen; it's stored encrypted (sealing.py).
    seen_stored: Mapped[dict | str] = mapped_column("seen", JSON, nullable=False)
    seen = sealed_property("seen")

    # The type you chose, if the guess was wrong or missing (network_types.KINDS).
    kind: Mapped[str | None] = mapped_column(String(20), nullable=True)

    is_router: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Found on the first day: part of the starting list, so never called new.
    starting: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, index=True, nullable=False)

    # "Do you recognize this device?": mine, not_mine or not_sure. Empty: not answered.
    answer: Mapped[str | None] = mapped_column(String(10), nullable=True)
    answered_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    # Steps ticked off, for "Not mine" and for the type's checklist (network_steps.py): {key: date}.
    steps: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)

    # The same device elsewhere in Security Hub.
    asset_id: Mapped[int | None] = mapped_column(
        ForeignKey("assets.id", ondelete="SET NULL"), index=True, nullable=True
    )
    computer_id: Mapped[int | None] = mapped_column(
        ForeignKey("devices.id", ondelete="SET NULL"), index=True, nullable=True
    )
    phone_id: Mapped[int | None] = mapped_column(
        ForeignKey("mobile_devices.id", ondelete="SET NULL"), index=True, nullable=True
    )

    # Whose it is: a member, or a simple name. At most one of the two.
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    person_id: Mapped[int | None] = mapped_column(
        ForeignKey("network_people.id", ondelete="SET NULL"), index=True, nullable=True
    )


class NetworkDoorCheck(WorkspaceScoped, Base):
    """Which doors are open on one of your devices: one row for each device someone agreed to check.

    The last results stay while a new check is on its way (network_doors.py).
    """

    __tablename__ = "network_door_checks"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    device_id: Mapped[int] = mapped_column(
        ForeignKey("network_devices.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )

    # Every check is agreed to by itself: this is the latest one.
    agreed_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    asked_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)

    # waiting, running, done or problem
    state: Mapped[str] = mapped_column(String(10), default="waiting", nullable=False)
    problem: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # When the device was last touched: at most once an hour.
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    # {open, answered, allowed}. Read it as .results; it's stored encrypted (sealing.py).
    results_stored: Mapped[dict | str] = mapped_column("results", JSON, nullable=False)
    results = sealed_property("results")
    results_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class NetworkScore(WorkspaceScoped, Base):
    """The network score at a point in time (network_score.py). A row only when it changes."""

    __tablename__ = "network_scores"

    id: Mapped[int] = mapped_column(Id, primary_key=True)

    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, index=True, nullable=False)

    # Empty: too little was checked for a number.
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # How many checks it's based on.
    checked: Mapped[int] = mapped_column(Integer, nullable=False)


class SignupLink(Base):
    """A one-time link from the server's admin that lets someone create an
    account in a new workspace of their own (SIGNUP_MODE=invite).

    Not part of any workspace, unlike Invite, which joins an existing one.
    Only the token's SHA-256 hash is stored. A link works once, until it
    expires, and not after it's cancelled.
    """

    __tablename__ = "signup_links"

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)

    # Who it's for, as the admin wrote it ("Mum"). Only a label.
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)

    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    used_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    # When its expiry was written to the audit log, so that happens once.
    expiry_logged_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class Feedback(Base):
    """A message someone sent with "Send feedback", for the server's admin.

    Not part of any workspace's own data: only the admin reads it, across all
    workspaces. It's deleted with the account that sent it. The page is a page
    name or path with anything after "?" or "#" removed, so the tokens in
    invite and sign-up links can never end up here.
    """

    __tablename__ = "feedback"

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)

    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    # The workspace's checklist when it was sent: "personal" or "business".
    account_type: Mapped[str] = mapped_column(String(20), nullable=False)
    page: Mapped[str] = mapped_column(String(100), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)

    # "new", then "read" or "resolved", as the admin marks it.
    status: Mapped[str] = mapped_column(String(20), default="new", server_default="new", nullable=False)
    status_changed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class UsageEvent(WorkspaceScoped, Base):
    """One thing a workspace did, for the admin's usage totals (see usage.py).

    Only what happened and when: no person, no device names, no text. The
    admin sees counts across workspaces, never these rows. Deleted with the
    workspace.
    """

    __tablename__ = "usage_events"

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    event: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, index=True, nullable=False)


class PageCount(WorkspaceScoped, Base):
    """How often a page or a main button was used in one week, for the workspace's owner.

    Not who, and nothing that was typed. Unlike UsageEvent, no admin ever sees these.
    """

    __tablename__ = "page_counts"
    __table_args__ = (UniqueConstraint("workspace_id", "week", "name", name="uq_page_counts_week_name"),)

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    # The Monday it starts on.
    week: Mapped[date] = mapped_column(Date, nullable=False)
    name: Mapped[str] = mapped_column(String(40), nullable=False)
    times: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class DeletedWorkspace(Base):
    """The only trace a deleted workspace leaves: when it was deleted, and how.

    No names, emails or device details. Not part of any workspace (the
    workspace's own audit log is deleted with it), so it survives.
    """

    __tablename__ = "deleted_workspaces"

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    # The deleted workspace's number. A bare id: no foreign key, since that row is gone.
    workspace_id: Mapped[int] = mapped_column(Integer, nullable=False)
    deleted_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)
    # "owner" (in the app) or "command line" (python -m app.manage delete-workspace).
    method: Mapped[str] = mapped_column(String(20), nullable=False)


class EncryptionKey(Base):
    """Which data key encrypted values were made with (see sealing.py). NEVER the key itself.

    Empty while encryption is off. The key in use is the newest that's neither
    retired (replaced by another) nor lost.
    """

    __tablename__ = "encryption_keys"

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    # "mac", "windows", "linux", "hosted" or "test": where it was made.
    label: Mapped[str] = mapped_column(String(20), nullable=False)
    # Identifies the key. The key can't be worked out from it.
    fingerprint: Mapped[str] = mapped_column(String(19), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)
    retired_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    lost_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


# Encrypts values as they're saved, once encryption is on.
from . import models as _this_module  # noqa: E402

_register_sealing(_this_module)

# Registers the hooks that keep each workspace's data separate. Keep this
# last: tenancy lists the WorkspaceScoped models defined above it.
from . import tenancy  # noqa: E402,F401
