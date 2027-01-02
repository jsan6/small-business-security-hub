
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, computed_field, field_validator


# -----------------------------------------
# SHARED VALIDATION VALUES
# -----------------------------------------

Criticality = Literal["low", "medium", "high"]

AssetStatus = Literal[
    "active",
    "inactive",
    "maintenance",
    "retired",
    "lost",
]


# -----------------------------------------
# ASSET SCHEMAS
# -----------------------------------------

class AssetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    asset_type: str = Field(min_length=1, max_length=80)

    manufacturer: str | None = Field(default=None, max_length=120)
    model: str | None = Field(default=None, max_length=120)
    operating_system: str | None = Field(default=None, max_length=120)
    os_version: str | None = Field(default=None, max_length=80)

    owner: str | None = Field(default=None, max_length=160)

    criticality: Criticality = "medium"
    status: AssetStatus = "active"

    notes: str | None = None


class AssetImport(BaseModel):
    """A list from a spreadsheet, already read and checked by the person in their browser."""

    model_config = ConfigDict(extra="forbid")

    assets: list[AssetCreate] = Field(min_length=1, max_length=200)


class AssetUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=160)
    asset_type: str | None = Field(default=None, min_length=1, max_length=80)

    manufacturer: str | None = Field(default=None, max_length=120)
    model: str | None = Field(default=None, max_length=120)
    operating_system: str | None = Field(default=None, max_length=120)
    os_version: str | None = Field(default=None, max_length=80)

    owner: str | None = Field(default=None, max_length=160)

    criticality: Criticality | None = None
    status: AssetStatus | None = None

    notes: str | None = None


class AssetRead(AssetCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


# -----------------------------------------
# SECURITY ASSESSMENT SCHEMAS
# -----------------------------------------

class AssessmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    control_key: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=200)

    status: Literal[
        "not_assessed",
        "in_place",
        "needs_improvement",
        "not_in_place",
        "not_applicable",
    ] = "not_assessed"

    evidence_status: Literal[
        "not_provided",
        "customer_reported",
        "reviewed",
    ] = "not_provided"

    notes: str | None = None


class AssessmentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)

    status: Literal[
        "not_assessed",
        "in_place",
        "needs_improvement",
        "not_in_place",
        "not_applicable",
    ] | None = None

    evidence_status: Literal[
        "not_provided",
        "customer_reported",
        "reviewed",
    ] | None = None

    notes: str | None = None


class AssessmentRead(AssessmentCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    assessed_at: datetime


# -----------------------------------------
# RISK MANAGEMENT SCHEMAS
# -----------------------------------------

class RiskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)

    likelihood: Literal["low", "medium", "high"] = "medium"
    impact: Literal["low", "medium", "high"] = "medium"

    status: Literal[
        "open",
        "in_progress",
        "mitigated",
        "accepted",
    ] = "open"

    action: str | None = None


class RiskUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None

    likelihood: Literal["low", "medium", "high"] | None = None
    impact: Literal["low", "medium", "high"] | None = None

    status: Literal[
        "open",
        "in_progress",
        "mitigated",
        "accepted",
    ] | None = None

    action: str | None = None


class RiskRead(RiskCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


# -----------------------------------------
# REMEDIATION SCHEMAS
# -----------------------------------------

RemediationPriority = Literal["low", "medium", "high"]

RemediationStatus = Literal["todo", "in_progress", "blocked", "done"]


class RemediationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    owner: str | None = Field(default=None, max_length=160)
    due_date: date | None = None
    priority: RemediationPriority = "medium"
    status: RemediationStatus = "todo"
    risk_id: int | None = None
    control_key: str | None = Field(default=None, max_length=40)


class RemediationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    owner: str | None = Field(default=None, max_length=160)
    due_date: date | None = None
    priority: RemediationPriority | None = None
    status: RemediationStatus | None = None
    risk_id: int | None = None
    control_key: str | None = Field(default=None, max_length=40)


class RemediationRead(RemediationCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


# -----------------------------------------
# AUTHENTICATION SCHEMAS
# -----------------------------------------

UserRole = Literal["owner", "member", "viewer"]


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str
    role: UserRole
    is_active: bool
    must_change_password: bool
    created_at: datetime
    last_login_at: datetime | None
    # When two-step sign-in was turned on; empty when it's off.
    two_step_enabled_at: datetime | None = None
    email_proven: bool = Field(default=False, exclude=True)

    @computed_field
    @property
    def email_unconfirmed(self) -> bool:
        """They typed this address, and nobody has shown yet that it's theirs. Only where that could be done: email is set up."""
        from .email_sender import delivery

        return not self.email_proven and delivery() == "sent"


class MeRead(UserRead):
    """The signed-in person's own account. Only here, never in the People list,
    so owners can't tell which account runs the server."""

    is_admin: bool

    @computed_field
    @property
    def server_hosted(self) -> bool:
        """A shared server (SECURITY_HUB_HOSTED): whoever runs it does the
        backups, so the app doesn't offer them."""
        from . import tenancy

        return tenancy.hosted()


class PasswordWarning(BaseModel):
    # True: this sign-in's password is on the leaked-password list. None: not known.
    found: bool | None


class AuthStatus(BaseModel):
    setup_required: bool
    # Anyone can create their own workspace (SIGNUP_MODE=open on a shared server).
    signup_open: bool = False
    # closed, invite (only with a sign-up link) or open. See signup_links.py.
    signup_mode: Literal["closed", "invite", "open"] = "closed"
    # This server shows the demo at /demo (SECURITY_HUB_DEMO=1).
    demo: bool = False
    # Whether "Forgot your password?" can email a code. "caught": kept on the computer that runs this.
    reset_by_email: Literal["sent", "caught", "unavailable"] = "unavailable"
    user: MeRead | None


class SetupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)
    # Who this copy is for: one person or household, or a business or team.
    profile: Literal["personal", "business"] = "business"
    # Two letters, such as "US". Only hides advice that works in one country.
    country: str | None = Field(default=None, max_length=2, pattern="^[A-Z]{2}$")


class SignupRequest(SetupRequest):
    # Required when SIGNUP_MODE=invite: the token from the admin's sign-up link.
    signup_token: str | None = Field(default=None, max_length=200)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)
    # Needed when two-step sign-in is on.
    code: str | None = Field(default=None, max_length=40)


class TwoStepRequired(BaseModel):
    """The password was right; sign-in finishes with a code (POST /auth/login/two-step)."""
    two_step_required: Literal[True] = True


class TwoStepCode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=40)


class TwoStepPassword(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(min_length=1, max_length=256)


class TwoStepConfirm(BaseModel):
    """Password and code, for turning it off or getting new recovery codes."""
    model_config = ConfigDict(extra="forbid")

    password: str = Field(min_length=1, max_length=256)
    code: str = Field(min_length=1, max_length=40)


class OwnerCode(BaseModel):
    """The owner's own code, when the owner has two-step on."""
    model_config = ConfigDict(extra="forbid")

    code: str | None = Field(default=None, max_length=40)


class TwoStepSetup(BaseModel):
    # Shown once, while setting up. Sent with Cache-Control: no-store.
    # The QR code as an SVG data URI, ready for an <img>.
    qr_image: str
    key: str
    setup_link: str


class RecoveryCodes(BaseModel):
    codes: list[str]


class TwoStepStatus(BaseModel):
    enabled: bool
    enabled_at: datetime | None
    recovery_codes_left: int
    # Off, but a setup started in the last 15 minutes: Continue shows the same key.
    setup_pending: bool = False


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    role: UserRole = "member"
    temporary_password: str = Field(min_length=1, max_length=256)


# Spaces around a name don't count, so a name can't be only spaces.
PersonName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class NameUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: PersonName


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: PersonName | None = None
    role: UserRole | None = None
    is_active: bool | None = None


class PasswordReset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    temporary_password: str = Field(min_length=1, max_length=256)


# -----------------------------------------
# INVITE SCHEMAS
# -----------------------------------------

class InviteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: UserRole = "member"
    # Who it's for, so owners can tell pending invites apart. Optional.
    label: str | None = Field(default=None, max_length=120)


class InviteRead(BaseModel):
    id: int
    role: UserRole
    label: str | None
    created_at: datetime
    expires_at: datetime
    created_by: str | None  # the owner's name


class InviteCreated(InviteRead):
    # Shown once; only its hash is stored.
    token: str


class InviteToken(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=1, max_length=100)


class InvitePreview(BaseModel):
    """What someone holding a valid link may see before they accept."""

    workspace_name: str | None
    profile: Literal["personal", "business"]
    role: UserRole
    invited_by: str | None
    expires_at: datetime


class InviteAccept(InviteToken):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


# -----------------------------------------
# SIGN-IN HISTORY SCHEMAS
# -----------------------------------------

LoginOutcome = Literal["success", "wrong_password", "deactivated", "rate_limited", "unknown_account", "wrong_code", "code_locked"]


class LoginEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    occurred_at: datetime
    outcome: LoginOutcome
    ip_address: str | None
    browser: str | None
    os: str | None
    device_type: Literal["phone", "tablet", "computer", "unknown"]
    city: str | None
    country: str | None
    new_device: bool


class WorkspaceLoginEventRead(LoginEventRead):
    user_id: int | None
    user_name: str | None
    user_email: str | None


class RepeatedFailures(BaseModel):
    """An account with several failed sign-ins in the last 24 hours."""

    user_id: int
    name: str
    email: str
    failures: int
    addresses: int  # how many different IP addresses they came from
    locked_for_seconds: int  # 0 unless sign-in is blocked right now


class WorkspaceLoginEvents(BaseModel):
    items: list[WorkspaceLoginEventRead]
    next_before_id: int | None
    repeated_failures: list[RepeatedFailures]


# -----------------------------------------
# DOMAIN CHECK SCHEMAS
# -----------------------------------------

class DomainCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=253)


class DomainScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["basic", "verified"] = "basic"


class DomainCheckResult(BaseModel):
    key: str
    title: str
    severity: Literal["critical", "high", "medium", "low", "info"]
    status: Literal["pass", "fail", "unknown", "info"]
    detail: str
    fix: str


class DomainScanSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    run_at: datetime
    kind: Literal["basic", "verified"]
    score: int | None
    certificate_expires_at: datetime | None


class DomainScanRead(DomainScanSummary):
    results: list[DomainCheckResult]
    # The details are encrypted and can't be opened (sealing.py), so they're empty here.
    unreadable: bool = False


class DomainRead(BaseModel):
    id: int
    name: str
    created_at: datetime
    verified_at: datetime | None
    # The TXT record to add at the domain to verify it, for this workspace only.
    verification_record: str
    # When the next full (verified) check is allowed, if not now.
    next_verified_scan_at: datetime | None
    latest_scan: DomainScanRead | None
    history: list[DomainScanSummary]
    # {checked_at, expires_at, problem} while an owner has its certificate watched (certificate_watch.py).
    certificate_watch: dict | None = None


# -----------------------------------------
# PHONES AND TABLETS (self-checked; see mobile_checks.py)
# -----------------------------------------

MobileKind = Literal["iphone", "ipad", "android"]
MobileAnswer = Literal["done", "not_yet", "not_sure"]


class MobileDeviceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    kind: MobileKind
    # Whose it is. Left out: the person adding it. Only owners may pick
    # someone else, or nobody (null) for a shared device.
    owner_user_id: int | None = None


class MobileDeviceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    owner_user_id: int | None = None  # owners only; null for nobody


class MobileCheckCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: dict[str, MobileAnswer]
    os_version: str | None = Field(default=None, max_length=40)


class MobileCheckDefinition(BaseModel):
    id: str
    title: str
    why: str
    how: str
    core: bool


class MobileCheckRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    checked_at: datetime
    checked_by: str | None
    os_version: str | None
    done: int
    not_done: int
    answers: dict[str, MobileAnswer]
    # The details are encrypted and can't be opened (sealing.py), so they're empty here.
    unreadable: bool = False


class MobileDeviceRead(BaseModel):
    id: int
    name: str
    kind: MobileKind
    owner_user_id: int | None
    owner_name: str | None
    created_at: datetime
    latest_check: MobileCheckRead | None
    # Last checked over 90 days ago: time to check again.
    recheck_due: bool
    # Last checked over 180 days ago: it no longer counts in the score.
    stale: bool
    # Whether the signed-in person may check, rename or remove it.
    can_manage: bool


# -----------------------------------------
# AUDIT LOG SCHEMAS
# -----------------------------------------

class AuditEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    occurred_at: datetime
    actor_user_id: int | None
    actor_email: str | None
    action: str
    entity_type: str | None
    entity_id: str | None
    summary: str
    changes: dict | None
    ip_address: str | None
    user_agent: str | None


class AuditPage(BaseModel):
    items: list[AuditEventRead]
    # Pass as before_id to get the next (older) page; null when there are no more.
    next_before_id: int | None


class BackupRead(BaseModel):
    name: str
    kind: str
    created_at: datetime
    size_bytes: int
    before_encryption: bool


class BackupStatus(BaseModel):
    encryption_fingerprint: str | None  # identifies the key in use; never the key
    supported: bool
    automatic: bool
    keep_automatic: int
    directory: str | None
    last_backup_at: datetime | None
    backups: list[BackupRead]


class RestoreResult(BaseModel):
    restored: bool
    previous_data_backup: str


class SecurityScore(BaseModel):
    score: int
    controls_points: int
    risks_points: int
    actions_points: int
    controls_max: int
    risks_max: int
    actions_max: int
    controls_counted: int
    controls_in_place: int
    controls_needs_improvement: int
    controls_not_in_place: int
    controls_not_assessed: int
    controls_not_applicable: int
    open_risks: dict[str, int]
    overdue_actions: int
    # None until a paired device has reported a pass or fail (devices_max is then 0).
    devices_points: int | None
    devices_max: int
    devices_reporting: int
    device_checks_passed: int
    device_checks_failed: int
    # Self-checked phones and tablets, counted at half weight while under 180 days old.
    self_checked_devices: int = 0
    self_checks_done: int = 0
    self_checks_not_done: int = 0
    self_checks_stale: int = 0
    # None while the Network page has no score (network_max is then 0). network_score is out of 100.
    network_points: int | None = None
    network_max: int = 0
    network_score: int | None = None
    # None until enough online accounts are listed (account_score.py).
    accounts_points: int | None = None
    accounts_max: int = 0


class ScoreReason(BaseModel):
    """What moved one part of the score (score_story.py)."""

    part: Literal["controls", "devices", "risks", "actions", "network", "accounts"]
    gain: int
    # What somebody did, or "late" when a task's date passed. None: only the part is known.
    did: Literal["create", "update", "delete", "late", "switched", "joined", "left"] | None
    name: str | None
    control: str | None
    status: str | None


class ScorePoint(BaseModel):
    recorded_at: datetime
    score: int
    why: list[ScoreReason]


class ScoreThing(BaseModel):
    kind: Literal["account", "computer", "phone", "late", "risk", "control", "question"]
    page: Literal["Online accounts", "Devices", "Remediation", "Risk Register", "Security Assessments"]
    name: str | None
    count: int | None
    control: str | None
    # On top of the ones before it.
    gain: int


class ScoreUp(BaseModel):
    # After all of these, if nothing else changes.
    score: int
    things: list[ScoreThing]


class Overview(BaseModel):
    score: SecurityScore | None
    history: list[ScorePoint]
    up: ScoreUp | None


class WorkspaceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    profile: Literal["personal", "business"]
    name: str | None
    country: str | None
    # Count how often pages are used, for the owners (see usage.py).
    count_pages: bool


class WorkspaceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile: Literal["personal", "business"] | None = None
    name: str | None = Field(default=None, max_length=120)
    country: str | None = Field(default=None, max_length=2, pattern="^[A-Z]{2}$")
    count_pages: bool | None = None


# -----------------------------------------
# REMINDERS
# -----------------------------------------

class ReminderRead(BaseModel):
    key: str
    kind: Literal["task_overdue", "task_due_soon", "risk_stale", "checklist_review", "backup", "backup_copy", "device_quiet", "device_failing", "device_outdated", "wrapped", "domain_certificate", "phone_to_fix", "phone_recheck", "two_step_off", "two_step_alert", "new_sign_in", "email_unconfirmed", "network_new", "network_weakness", "network_door", "bad_day", "breach", "helper_waiting", "guide", "calendar", "app_weakness"]
    severity: Literal["urgent", "warning", "info"]
    title: str
    detail: str
    # The page that deals with it, by its name in the app's navigation.
    page: Literal["Remediation", "Risk Register", "Security Assessments", "Account", "Devices", "Wrapped", "Domain check", "Two-step sign-in", "Change password", "Your email address", "Network", "Online accounts", "Family helper", "Guides", "Overview"]
    # The date it is about: a due date, a last update, the oldest answer, the last backup.
    on: date | None = None


class RemindersRead(BaseModel):
    items: list[ReminderRead]
    # How many are dismissed or snoozed right now.
    hidden: int


class ReminderKey(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=160, pattern=r"^[A-Za-z0-9_:.\-]+$")


class ReminderSnooze(ReminderKey):
    # Show it again on this date (in the person's own calendar).
    until: date
    # What date it is for them now. The server's own can be a day ahead in the evening.
    today: date | None = None


# -----------------------------------------
# DEVICES
# -----------------------------------------
#
# The checker's report format (agent/checker/report.py). Every level forbids
# extra fields: the server only accepts what the checker promises to collect,
# so a report carrying anything more (a serial number, a user name) is refused.

CheckStatus = Literal["pass", "fail", "unknown"]


class DeviceCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9_]{1,60}$")
    title: str = Field(min_length=1, max_length=120)
    status: CheckStatus
    evidence: str = Field(max_length=300)
    fix: str | None = Field(default=None, max_length=1000)


class DeviceIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str = Field(min_length=1, max_length=120)
    os_name: str = Field(min_length=1, max_length=40)
    os_version: str = Field(min_length=1, max_length=40)


class DeviceReportSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    passed: int = Field(ge=0, le=100, alias="pass")
    fail: int = Field(ge=0, le=100)
    unknown: int = Field(ge=0, le=100)


class DeviceApp(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # A newer checker may send one this server doesn't know: that one is ignored (app_watch.py).
    key: str = Field(min_length=1, max_length=30, pattern=r"^[a-z0-9_]+$")
    version: str = Field(min_length=1, max_length=40, pattern=r"^[0-9][0-9A-Za-z.\-]*$")


class DeviceReportUpload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    checker_version: str = Field(min_length=1, max_length=20, pattern=r"^[0-9A-Za-z.\-+]+$")
    collected_at: datetime
    platform: Literal["macos", "windows"]
    device: DeviceIdentity
    summary: DeviceReportSummary
    checks: list[DeviceCheck] = Field(min_length=1, max_length=50)
    # The versions of a few well-known apps. Left out by older checkers, and by Windows ones.
    apps: list[DeviceApp] | None = Field(default=None, max_length=100)


class DevicePairRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=8, max_length=20)
    report: DeviceReportUpload


class DevicePaired(BaseModel):
    device_id: int
    name: str
    # Shown once, to the checker. Only its hash is kept.
    token: str


class InstallCommand(BaseModel):
    platform: Literal["macos", "windows"]
    command: str
    sha256: str
    version: str
    size: int


class PairingCodeCreated(BaseModel):
    code: str
    expires_at: datetime


class DeviceRename(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)


class DeviceLatestReport(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    received_at: datetime
    collected_at: datetime
    checker_version: str
    passed: int
    failed: int
    unknown: int
    checks: list[DeviceCheck]
    # The details are encrypted and can't be opened (sealing.py), so they're empty here.
    unreadable: bool = False


class DeviceAppRead(BaseModel):
    key: str
    name: str
    version: str
    # Since when this version is there, as far as this server knows.
    since: date
    # {id, name, added}: a weakness listed after that.
    may: dict | None


class DeviceAppsRead(BaseModel):
    # When this server got the public list. None: it has none, so nothing was compared.
    list_date: date | None
    apps: list[DeviceAppRead]


class DeviceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    platform: str
    model: str
    os_name: str
    os_version: str
    paired_at: datetime
    last_report_at: datetime | None
    latest_report: DeviceLatestReport | None = None
    # The newer checker version this Security Hub offers, if the device's is older.
    checker_update: str | None = None
    # A few well-known apps and what may be wrong with them (app_watch.py). None: its checker doesn't look yet.
    apps: DeviceAppsRead | None = None


# -----------------------------------------
# SECURITY WRAPPED (summary figures only, see wrapped.py)
# -----------------------------------------

class WrappedParts(BaseModel):
    score: int
    controls_points: int
    risks_points: int
    actions_points: int
    devices_points: int | None
    network_points: int | None
    accounts_points: int | None
    controls_max: int
    risks_max: int
    actions_max: int
    devices_max: int
    network_max: int
    accounts_max: int


class WrappedWin(BaseModel):
    kind: Literal["score_rise", "risk_mitigated"]
    # score_rise
    rise: int | None = None
    part: Literal["controls", "devices", "network", "accounts", "risks", "actions"] | None = None
    on: date | None = None
    # risk_mitigated
    title: str | None = None
    level: Literal["critical", "high", "medium", "low"] | None = None


class WrappedDevices(BaseModel):
    steady: int
    tracked: int
    not_enough_history: int


class WrappedCloser(BaseModel):
    name: str
    closed: int


class WrappedRead(BaseModel):
    month: str
    first_month: str | None
    # False for the current month, which is counted up to today.
    complete: bool
    through: date
    profile: Literal["personal", "business"]
    quiet: bool
    score_start: int | None
    score_end: int | None
    end_parts: WrappedParts | None
    devices_joined_on: date | None
    # The same for the network score.
    network_joined_on: date | None
    accounts_joined_on: date | None
    actions_completed: int
    risks_mitigated: int
    controls_in_place: int
    biggest_win: WrappedWin | None
    clear_days: int
    scored_days: int
    devices: WrappedDevices
    top_closers: list[WrappedCloser]


# -----------------------------------------
# Weekly email summary
# -----------------------------------------


class EmailSettingsRead(BaseModel):
    # Whether this server can send email at all (set up by whoever runs it).
    available: bool
    problem: str | None
    # Whether this person's address is confirmed: nothing is sent before that.
    confirmed: bool
    weekly_summary: bool
    time_zone: str
    last_sent_at: datetime | None
    last_error: str | None


class EmailSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weekly_summary: bool
    time_zone: str = Field(min_length=1, max_length=64)


class EmailPreviewRead(BaseModel):
    subject: str
    text: str
    html: str
    would_send: bool


class EmailUnsubscribeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=1, max_length=200)


# -----------------------------------------
# Admin (server-wide totals only)
# -----------------------------------------


class AdminOverview(BaseModel):
    workspaces: int
    personal_workspaces: int
    business_workspaces: int
    accounts: int
    active_accounts: int
    new_accounts_7_days: int
    new_accounts_30_days: int


SignupLinkStatus = Literal["unused", "used", "expired", "cancelled"]


class SignupLinkCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, max_length=120)


class SignupLinkRead(BaseModel):
    """A sign-up link without its token, which is shown only once."""

    id: int
    label: str | None
    status: SignupLinkStatus
    created_at: datetime
    expires_at: datetime
    used_at: datetime | None
    cancelled_at: datetime | None


class SignupLinkCreated(SignupLinkRead):
    token: str


class SignupLinksPage(BaseModel):
    mode: Literal["closed", "invite", "open"]
    # Why sign-up is closed when it may not be meant to be (no secrets).
    warning: str | None
    links: list[SignupLinkRead]


class SignupLinkToken(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=1, max_length=200)


class SignupLinkPreview(BaseModel):
    expires_at: datetime


# -----------------------------------------
# Feedback ("Send feedback", read by the server's admin)
# -----------------------------------------

FEEDBACK_MAX_LENGTH = 2000
FeedbackStatus = Literal["new", "read", "resolved"]


def clean_page(value: str) -> str:
    """A page name or path only: anything after "?" or "#" is dropped, so a
    link's token (#invite=…, #signup=…, ?token=…) is never kept."""
    page = value.split("#", 1)[0].split("?", 1)[0]
    page = "".join(ch for ch in page if ch.isprintable()).strip()
    return page[:100] or "Unknown"


class FeedbackCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(max_length=FEEDBACK_MAX_LENGTH * 2)  # checked properly below, after trimming
    page: str = Field(default="", max_length=100)

    @field_validator("message")
    @classmethod
    def _message(cls, value: str) -> str:
        value = value.replace("\x00", "").strip()
        if not value:
            raise ValueError("Write a message first.")
        if len(value) > FEEDBACK_MAX_LENGTH:
            raise ValueError(f"Keep it under {FEEDBACK_MAX_LENGTH:,} characters.")
        return value

    # Before the length check: a long address is shortened, never a reason to refuse the message.
    @field_validator("page", mode="before")
    @classmethod
    def _page(cls, value):
        return clean_page(value) if isinstance(value, str) else value


class FeedbackUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: FeedbackStatus


class FeedbackRead(BaseModel):
    id: int
    created_at: datetime
    account_type: str
    page: str
    message: str
    status: FeedbackStatus
    status_changed_at: datetime | None
    sender_name: str | None
    sender_email: str | None
    workspace_name: str | None


class FeedbackPage(BaseModel):
    counts: dict[FeedbackStatus, int]
    items: list[FeedbackRead]


# -----------------------------------------
# Usage counts (admin only; see usage.py)
# -----------------------------------------

class UsageEventTotals(BaseModel):
    event: str
    total: int
    workspaces: int  # how many workspaces did this at least once
    last_7_days: int
    last_30_days: int
    weekly: list[int]  # oldest week first, matching week_starts


class UsageSummary(BaseModel):
    week_starts: list[datetime]
    events: list[UsageEventTotals]


# -----------------------------------------
# "I think I got hacked" (see bad_day.py)
# -----------------------------------------

class SignedOutOthers(BaseModel):
    signed_out: int


class SignInChange(BaseModel):
    action: str
    occurred_at: datetime
    by_you: bool


class NoticedDevice(BaseModel):
    name: str
    kind: Literal["computer", "phone"]
    # None when it was never checked.
    to_fix: int | None
    checked_at: datetime | None


class Noticed(BaseModel):
    days: int
    new_devices: list[LoginEventRead]
    wrong_passwords: int
    wrong_codes: int
    changes: list[SignInChange]
    devices: list[NoticedDevice]


BadDayHappened = Literal["signin", "email", "money", "device", "clicked", "code", "files", "unsure"]
BadDayAccount = Literal["email", "bank", "apple", "google", "microsoft", "hub", "phone", "other"]
# A step's id in frontend/src/data/badDay.ts. Too short for anything private.
BadDayStep = Annotated[str, StringConstraints(pattern=r"^[a-z]+(-[a-z]+){1,3}$", max_length=30)]


class BadDaySave(BaseModel):
    """Only choices, never free text, so nobody can type a password into it."""

    model_config = ConfigDict(extra="forbid")

    happened: list[BadDayHappened] = Field(max_length=8)
    accounts: list[BadDayAccount] = Field(max_length=8)
    can_sign_in: Literal["yes", "no", "unknown"] | None = None
    in_us: bool = True
    marks: dict[BadDayStep, Literal["done", "skipped"]] = Field(max_length=60)
    finished: bool = False
    # At home, whether the other owners may know. Only counts the first time.
    tell_owner: bool | None = None


class BadDayMark(BaseModel):
    how: Literal["done", "skipped"] = Field(alias="as")
    at: datetime


class BadDayAnswers(BaseModel):
    happened: list[BadDayHappened]
    accounts: list[BadDayAccount]
    can_sign_in: Literal["yes", "no", "unknown"] | None
    in_us: bool
    marks: dict[str, BadDayMark]


class BadDayRead(BaseModel):
    started_at: datetime
    changed_at: datetime
    finished_at: datetime | None
    owner_told: bool
    # None with `unreadable` when the data key it needs isn't here.
    answers: BadDayAnswers | None
    unreadable: bool


class BadDayWhoKnows(BaseModel):
    """Which owners would see that this person started, and whether that's up to them."""

    names: list[str]
    choice: Literal["always", "ask", "nobody"]
