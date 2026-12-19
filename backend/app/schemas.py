
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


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

UserRole = Literal["owner", "member"]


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


class AuthStatus(BaseModel):
    setup_required: bool
    user: UserRead | None


class SetupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)
    # Who this copy is for: one person or household, or a business or team.
    profile: Literal["personal", "business"] = "business"


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    role: UserRole = "member"
    temporary_password: str = Field(min_length=1, max_length=256)


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    role: UserRole | None = None
    is_active: bool | None = None


class PasswordReset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    temporary_password: str = Field(min_length=1, max_length=256)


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


class BackupStatus(BaseModel):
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


class ScorePoint(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    recorded_at: datetime
    score: int


class Overview(BaseModel):
    score: SecurityScore | None
    history: list[ScorePoint]


class WorkspaceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    profile: Literal["personal", "business"]
    name: str | None


class WorkspaceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile: Literal["personal", "business"] | None = None
    name: str | None = Field(default=None, max_length=120)


# -----------------------------------------
# REMINDERS
# -----------------------------------------

class ReminderRead(BaseModel):
    key: str
    kind: Literal["task_overdue", "task_due_soon", "risk_stale", "checklist_review", "backup"]
    severity: Literal["urgent", "warning", "info"]
    title: str
    detail: str
    # The page that deals with it, by its name in the app's navigation.
    page: Literal["Remediation", "Risk Register", "Security Assessments", "Account"]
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
