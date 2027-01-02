import logging
from contextlib import asynccontextmanager, nullcontext

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from .database import NullCharacterError, contains, get_db
from . import backup, db_lock, models, outbox, schemas, score, score_story, score_up, sealing, usage
from .audit import Audit, snapshot
from .audit_api import router as audit_router
from .backup_api import router as backup_router
from .workspace import router as workspace_router
from .reminders import router as reminders_router
from .devices import router as devices_router
from .wrapped import router as wrapped_router
from .checker_download import router as checker_router
from .invites import router as invites_router
from .login_events_api import router as sign_ins_router
from .domains_api import router as domains_router
from .mobile_api import router as mobile_router
from .email_address_api import router as email_address_router
from .email_api import router as email_router
from .admin_api import router as admin_router
from .feedback import router as feedback_router
from .usage import router as usage_router
from .deletion import router as deletion_router
from .bad_day import router as bad_day_router
from .helpers import router as helpers_router
from .breach_watch import router as breach_watch_router, startup_warning as _breach_warning
from .calendar_api import router as calendar_router
from .leaving import router as leaving_router
from .questionnaire import router as questionnaire_router
from .guides import router as guides_router
from .next_step import router as next_step_router
from .online_accounts import router as online_accounts_router
from .privacy import router as privacy_router
from .two_step_api import router as two_step_router
from .password_reset_api import router as password_reset_router
from .auth import current_user, get_audit, router as auth_router, users_router
from .security import CSRF_HEADER, CSRF_HEADER_VALUE
from . import pwned_passwords
from .network_api import router as network_router

from .guards import BodyLimit, DevelopmentCORS, say_what_was_wrong

# Said once when the server starts (both app.serve and uvicorn --reload),
# so a broken certificate setup can't quietly turn the leaked-password check off.
if _certificate_warning := pwned_passwords.startup_warning():
    logging.getLogger("security_hub").warning(_certificate_warning)
if _breach_problem := _breach_warning():
    logging.getLogger("security_hub").warning(_breach_problem)

# The schema is managed by Alembic. Run `alembic upgrade head` (new database) or
# `python -m app.manage apply-migrations` (existing one) from backend/ before
# starting the API; the app no longer creates tables on startup.


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Hold the database's lock while `uvicorn app.main:app` runs. app.serve takes it itself.

    Refuses to start on a database that's older or newer than this code, or
    that isn't encrypted, or whose key isn't here.
    """
    with db_lock.hold(backup.database_path()) if backup.supported() else nullcontext():
        if problem := backup.version_problem():
            raise backup.BackupError(problem)
        if backup.supported() or backup.engine.dialect.name == "postgresql":
            with Session(backup.engine) as db:
                if problem := sealing.why_not_ready(db):
                    raise backup.BackupError(problem)
        try:
            yield
        finally:
            outbox.outbox.stop()


app = FastAPI(
    title="Small Business Security Hub API",
    version="0.3.0",
    lifespan=lifespan,
    description=(
        "The server behind Security Hub: what you have, what to do next, and who does it."
    ),
)
app.add_exception_handler(RequestValidationError, say_what_was_wrong)


@app.exception_handler(NullCharacterError)
async def refuse_null_characters(_request: Request, error: NullCharacterError):
    return JSONResponse({"detail": error.message}, status_code=422)


# Reject state-changing requests that lack the CSRF header (see security.py).
# Registered before CORS so that CORS wraps it and its 403s carry CORS headers.
@app.middleware("http")
async def require_csrf_header(request: Request, call_next):
    if (
        request.method in {"POST", "PUT", "PATCH", "DELETE"}
        and request.headers.get(CSRF_HEADER) != CSRF_HEADER_VALUE
    ):
        return JSONResponse(
            {"detail": f"Missing {CSRF_HEADER} header"}, status_code=403
        )

    return await call_next(request)


# For local development only, where the pages are on port 5173. Off under app.serve (see guards.py).
app.add_middleware(
    DevelopmentCORS,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Last added, so it's outermost: nothing reads a body before its size is known.
app.add_middleware(BodyLimit)

# -----------------------------------------
# GENERAL
# -----------------------------------------

@app.get("/")
def root():
    return {
        "name": "Small Business Security Hub",
        "version": app.version,
        "status": "operational",
        "docs": "/docs",
    }


@app.get("/health")
def health():
    return {"status": "ok", "version": app.version}


# -----------------------------------------
# SIGNED-IN ROUTES
# -----------------------------------------

# Every route on this router requires a signed-in user (see auth.py).
api = APIRouter(dependencies=[Depends(current_user)])


# -----------------------------------------
# ASSET INVENTORY
# -----------------------------------------

@api.post(
    "/assets",
    response_model=schemas.AssetRead,
    status_code=201,
)
def create_asset(
    payload: schemas.AssetCreate,
    db: Session = Depends(get_db),
    audit: Audit = Depends(get_audit),
):
    item = models.Asset(**payload.model_dump())

    db.add(item)
    audit.created("asset", item)
    usage.record(db, "asset_added")
    db.commit()
    db.refresh(item)

    return item


@api.post("/assets/import", response_model=list[schemas.AssetRead], status_code=201)
def import_assets(
    payload: schemas.AssetImport,
    db: Session = Depends(get_db),
    audit: Audit = Depends(get_audit),
):
    """Add a whole list at once: all of it, or none."""
    items = [models.Asset(**asset.model_dump()) for asset in payload.assets]
    db.add_all(items)
    for item in items:
        audit.created("asset", item)
        usage.record(db, "asset_added")
    db.commit()
    return items


@api.get("/assets")
def list_assets(
    search: str | None = None,
    asset_type: str | None = None,
    status: str | None = None,
    criticality: str | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
):
    statement = select(models.Asset)

    if search:
        term = search.strip()
        statement = statement.where(
            or_(
                contains(models.Asset.name, term),
                contains(models.Asset.manufacturer, term),
                contains(models.Asset.model, term),
                contains(models.Asset.owner, term),
            )
        )

    if asset_type:
        statement = statement.where(
            models.Asset.asset_type == asset_type
        )

    if status:
        statement = statement.where(
            models.Asset.status == status
        )

    if criticality:
        statement = statement.where(
            models.Asset.criticality == criticality
        )

    total = db.scalar(
        select(func.count()).select_from(
            statement.order_by(None).subquery()
        )
    )

    items = db.scalars(
        statement.order_by(models.Asset.id)
        .offset(skip)
        .limit(limit)
    ).all()

    return {
        "items": items,
        "total": total,
        "skip": skip,
        "limit": limit,
    }


@api.get("/assets/{asset_id}", response_model=schemas.AssetRead)
def get_asset(
    asset_id: int,
    db: Session = Depends(get_db),
):
    item = db.get(models.Asset, asset_id)

    if item is None:
        raise HTTPException(404, "That isn't on your list any more.")

    return item


@api.patch("/assets/{asset_id}", response_model=schemas.AssetRead)
def update_asset(
    asset_id: int,
    payload: schemas.AssetUpdate,
    db: Session = Depends(get_db),
    audit: Audit = Depends(get_audit),
):
    item = db.get(models.Asset, asset_id)

    if item is None:
        raise HTTPException(404, "That isn't on your list any more.")

    changes = payload.model_dump(exclude_unset=True)
    before = snapshot("asset", item)

    for field, value in changes.items():
        setattr(item, field, value)

    audit.updated("asset", item, before)
    db.commit()
    db.refresh(item)

    return item


@api.delete("/assets/{asset_id}", status_code=204)
def delete_asset(
    asset_id: int,
    db: Session = Depends(get_db),
    audit: Audit = Depends(get_audit),
):
    item = db.get(models.Asset, asset_id)

    if item is None:
        raise HTTPException(404, "That isn't on your list any more.")

    audit.deleted("asset", item)
    db.delete(item)
    db.commit()

    return None


# -----------------------------------------
# SECURITY ASSESSMENTS
# -----------------------------------------

@api.post(
    "/assessments",
    response_model=schemas.AssessmentRead,
    status_code=201,
)
def create_assessment(
    payload: schemas.AssessmentCreate,
    db: Session = Depends(get_db),
    audit: Audit = Depends(get_audit),
):
    item = models.ControlAssessment(**payload.model_dump())

    db.add(item)
    audit.created("assessment", item)
    if item.status == "in_place":
        usage.record(db, "control_in_place")
    db.commit()
    db.refresh(item)

    return item


@api.get("/assessments", response_model=list[schemas.AssessmentRead])
def list_assessments(db: Session = Depends(get_db)):
    return db.scalars(
        select(models.ControlAssessment).order_by(
            models.ControlAssessment.id
        )
    ).all()


@api.patch(
    "/assessments/{assessment_id}",
    response_model=schemas.AssessmentRead,
)
def update_assessment(
    assessment_id: int,
    payload: schemas.AssessmentUpdate,
    db: Session = Depends(get_db),
    audit: Audit = Depends(get_audit),
):
    item = db.get(models.ControlAssessment, assessment_id)

    if item is None:
        raise HTTPException(404, "That answer isn't there any more.")

    changes = payload.model_dump(exclude_unset=True)
    before = snapshot("assessment", item)
    was_in_place = item.status == "in_place"

    for field, value in changes.items():
        setattr(item, field, value)

    # Any update counts as re-assessing the control.
    item.assessed_at = models.utc_now()

    audit.updated("assessment", item, before)
    if item.status == "in_place" and not was_in_place:
        usage.record(db, "control_in_place")
    db.commit()
    db.refresh(item)

    return item


@api.delete("/assessments/{assessment_id}", status_code=204)
def delete_assessment(
    assessment_id: int,
    db: Session = Depends(get_db),
    audit: Audit = Depends(get_audit),
):
    item = db.get(models.ControlAssessment, assessment_id)

    if item is None:
        raise HTTPException(404, "That answer isn't there any more.")

    audit.deleted("assessment", item)
    db.delete(item)
    db.commit()

    return None


# -----------------------------------------
# RISK REGISTER
# -----------------------------------------

@api.post(
    "/risks",
    response_model=schemas.RiskRead,
    status_code=201,
)
def create_risk(
    payload: schemas.RiskCreate,
    db: Session = Depends(get_db),
    audit: Audit = Depends(get_audit),
):
    item = models.Risk(**payload.model_dump())

    db.add(item)
    audit.created("risk", item)
    db.commit()
    db.refresh(item)

    return item


@api.get("/risks", response_model=list[schemas.RiskRead])
def list_risks(db: Session = Depends(get_db)):
    return db.scalars(
        select(models.Risk).order_by(models.Risk.id)
    ).all()


@api.patch("/risks/{risk_id}", response_model=schemas.RiskRead)
def update_risk(
    risk_id: int,
    payload: schemas.RiskUpdate,
    db: Session = Depends(get_db),
    audit: Audit = Depends(get_audit),
):
    item = db.get(models.Risk, risk_id)

    if item is None:
        raise HTTPException(404, "Risk not found")

    changes = payload.model_dump(exclude_unset=True)
    before = snapshot("risk", item)

    for field, value in changes.items():
        setattr(item, field, value)

    audit.updated("risk", item, before)
    db.commit()
    db.refresh(item)

    return item


@api.delete("/risks/{risk_id}", status_code=204)
def delete_risk(
    risk_id: int,
    db: Session = Depends(get_db),
    audit: Audit = Depends(get_audit),
):
    item = db.get(models.Risk, risk_id)

    if item is None:
        raise HTTPException(404, "Risk not found")

    # Keep remediation actions, but unlink them from the deleted risk.
    unlinked = db.execute(
        update(models.RemediationAction)
        .where(models.RemediationAction.risk_id == risk_id)
        .values(risk_id=None)
    ).rowcount

    audit.deleted(
        "risk",
        item,
        note=f" ({unlinked} linked action{'s' if unlinked != 1 else ''} kept, unlinked)"
        if unlinked else "",
    )

    db.delete(item)
    db.commit()

    return None


# -----------------------------------------
# REMEDIATION
# -----------------------------------------

def _check_risk_exists(db: Session, risk_id: int | None):
    if risk_id is not None and db.get(models.Risk, risk_id) is None:
        raise HTTPException(422, f"Risk {risk_id} does not exist")


def _normalize_control_key(changes: dict):
    if changes.get("control_key"):
        changes["control_key"] = changes["control_key"].strip().upper()
    elif "control_key" in changes:
        changes["control_key"] = None


def _sync_completed_at(item: models.RemediationAction):
    if item.status == "done":
        item.completed_at = item.completed_at or models.utc_now()
    else:
        item.completed_at = None


@api.get(
    "/remediation",
    response_model=list[schemas.RemediationRead],
)
def list_remediation(
    status: str | None = None,
    risk_id: int | None = None,
    control_key: str | None = None,
    db: Session = Depends(get_db),
):
    statement = select(models.RemediationAction)

    if status:
        statement = statement.where(models.RemediationAction.status == status)

    if risk_id is not None:
        statement = statement.where(models.RemediationAction.risk_id == risk_id)

    if control_key:
        statement = statement.where(
            models.RemediationAction.control_key == control_key.strip().upper()
        )

    return db.scalars(
        statement.order_by(models.RemediationAction.id)
    ).all()


@api.post(
    "/remediation",
    response_model=schemas.RemediationRead,
    status_code=201,
)
def create_remediation(
    payload: schemas.RemediationCreate,
    db: Session = Depends(get_db),
    audit: Audit = Depends(get_audit),
):
    data = payload.model_dump()
    _check_risk_exists(db, data["risk_id"])
    _normalize_control_key(data)

    item = models.RemediationAction(**data)
    _sync_completed_at(item)

    db.add(item)
    audit.created("remediation", item)
    if item.status == "done":
        usage.record(db, "task_done")
    db.commit()
    db.refresh(item)

    return item


@api.patch(
    "/remediation/{action_id}",
    response_model=schemas.RemediationRead,
)
def update_remediation(
    action_id: int,
    payload: schemas.RemediationUpdate,
    db: Session = Depends(get_db),
    audit: Audit = Depends(get_audit),
):
    item = db.get(models.RemediationAction, action_id)

    if item is None:
        raise HTTPException(404, "That task isn't there any more.")

    changes = payload.model_dump(exclude_unset=True)

    if "risk_id" in changes:
        _check_risk_exists(db, changes["risk_id"])

    _normalize_control_key(changes)
    before = snapshot("remediation", item)
    was_done = item.status == "done"

    for field, value in changes.items():
        setattr(item, field, value)

    _sync_completed_at(item)
    audit.updated("remediation", item, before)
    if item.status == "done" and not was_done:
        usage.record(db, "task_done")

    db.commit()
    db.refresh(item)

    return item


@api.delete("/remediation/{action_id}", status_code=204)
def delete_remediation(
    action_id: int,
    db: Session = Depends(get_db),
    audit: Audit = Depends(get_audit),
):
    item = db.get(models.RemediationAction, action_id)

    if item is None:
        raise HTTPException(404, "That task isn't there any more.")

    audit.deleted("remediation", item)
    db.delete(item)
    db.commit()

    return None


# -----------------------------------------
# DASHBOARD
# -----------------------------------------

@api.get("/overview", response_model=schemas.Overview)
def overview(
    days: int = Query(default=365, ge=1, le=3650), db: Session = Depends(get_db), user: models.User = Depends(current_user),
):
    """The security score and its history. See score.py for how it's worked out."""
    # Overdue actions change with the date, not only when data is edited.
    current = score.record(db)
    db.commit()
    points = score.history(db, days)
    why = score_story.reasons(db, points)

    return {
        "score": current.as_dict() if current else None,
        "history": [{"recorded_at": point.recorded_at, "score": point.score, "why": why.get(point.id, [])} for point in points],
        "up": score_up.best(db, user, score.facts(db)),
    }


@api.get("/dashboard")
def dashboard(db: Session = Depends(get_db)):

    total_assets = db.scalar(
        select(func.count()).select_from(models.Asset)
    )

    high_criticality = db.scalar(
        select(func.count())
        .select_from(models.Asset)
        .where(
            models.Asset.criticality.in_(["high"])
        )
    )

    total_assessments = db.scalar(
        select(func.count())
        .select_from(models.ControlAssessment)
    )

    attention_needed = db.scalar(
        select(func.count())
        .select_from(models.ControlAssessment)
        .where(
            models.ControlAssessment.status.in_(
                ["needs_improvement", "not_in_place"]
            )
        )
    )

    open_risks = db.scalar(
        select(func.count())
        .select_from(models.Risk)
        .where(
            models.Risk.status.in_(["open", "in_progress"])
        )
    )

    return {
        "assets_tracked": total_assets or 0,
        "high_criticality_assets": high_criticality or 0,
        "controls_assessed": total_assessments or 0,
        "controls_needing_attention": attention_needed or 0,
        "open_risks": open_risks or 0,
        "note": (
            "These are counts of entered records, not a verified "
            "security rating."
        ),
    }


# -----------------------------------------
# ROUTERS
# -----------------------------------------

# include_router copies routes, so this must come after they are defined.
app.include_router(auth_router)
app.include_router(users_router)
app.include_router(audit_router)
app.include_router(backup_router)
app.include_router(workspace_router)
app.include_router(network_router)
app.include_router(reminders_router)
app.include_router(devices_router)
app.include_router(wrapped_router)
app.include_router(checker_router)
app.include_router(invites_router)
app.include_router(sign_ins_router)
app.include_router(domains_router)
app.include_router(mobile_router)
app.include_router(email_router)
app.include_router(admin_router)
app.include_router(feedback_router)
app.include_router(usage_router)
app.include_router(deletion_router)
app.include_router(privacy_router)
app.include_router(bad_day_router)
app.include_router(online_accounts_router)
app.include_router(breach_watch_router)
app.include_router(guides_router)
app.include_router(calendar_router)
app.include_router(leaving_router)
app.include_router(questionnaire_router)
app.include_router(next_step_router)
app.include_router(helpers_router)
app.include_router(two_step_router)
app.include_router(email_address_router)
app.include_router(password_reset_router)
app.include_router(api)
