
from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .database import get_db
from . import models, schemas

#browser runs the frontend on port 5173, while FastAPI runs on port 8000. We need to enable CORS so they can communicate.
from fastapi.middleware.cors import CORSMiddleware

# The schema is managed by Alembic. Run `alembic upgrade head` from backend/
# before starting the API; the app no longer creates tables on startup.

app = FastAPI(
    title="Small Business Security Hub API",
    version="0.3.0",
    description=(
        "Security documentation and remediation management platform. "
        "This MVP does not perform automated security scanning "
        "or provide compliance certification."
    ),
)
#allows the local React application to communicate with FastAPI. These origins are for local development, not a production deployment
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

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
# ASSET INVENTORY
# -----------------------------------------

@app.post(
    "/assets",
    response_model=schemas.AssetRead,
    status_code=201,
)
def create_asset(
    payload: schemas.AssetCreate,
    db: Session = Depends(get_db),
):
    item = models.Asset(**payload.model_dump())

    db.add(item)
    db.commit()
    db.refresh(item)

    return item


@app.get("/assets")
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
        term = f"%{search.strip()}%"
        statement = statement.where(
            or_(
                models.Asset.name.ilike(term),
                models.Asset.manufacturer.ilike(term),
                models.Asset.model.ilike(term),
                models.Asset.owner.ilike(term),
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


@app.get("/assets/{asset_id}", response_model=schemas.AssetRead)
def get_asset(
    asset_id: int,
    db: Session = Depends(get_db),
):
    item = db.get(models.Asset, asset_id)

    if item is None:
        raise HTTPException(404, "Asset not found")

    return item


@app.patch("/assets/{asset_id}", response_model=schemas.AssetRead)
def update_asset(
    asset_id: int,
    payload: schemas.AssetUpdate,
    db: Session = Depends(get_db),
):
    item = db.get(models.Asset, asset_id)

    if item is None:
        raise HTTPException(404, "Asset not found")

    changes = payload.model_dump(exclude_unset=True)

    for field, value in changes.items():
        setattr(item, field, value)

    db.commit()
    db.refresh(item)

    return item


@app.delete("/assets/{asset_id}", status_code=204)
def delete_asset(
    asset_id: int,
    db: Session = Depends(get_db),
):
    item = db.get(models.Asset, asset_id)

    if item is None:
        raise HTTPException(404, "Asset not found")

    db.delete(item)
    db.commit()

    return None


# -----------------------------------------
# SECURITY ASSESSMENTS
# -----------------------------------------

@app.post(
    "/assessments",
    response_model=schemas.AssessmentRead,
    status_code=201,
)
def create_assessment(
    payload: schemas.AssessmentCreate,
    db: Session = Depends(get_db),
):
    item = models.ControlAssessment(**payload.model_dump())

    db.add(item)
    db.commit()
    db.refresh(item)

    return item


@app.get("/assessments", response_model=list[schemas.AssessmentRead])
def list_assessments(db: Session = Depends(get_db)):
    return db.scalars(
        select(models.ControlAssessment).order_by(
            models.ControlAssessment.id
        )
    ).all()


@app.patch(
    "/assessments/{assessment_id}",
    response_model=schemas.AssessmentRead,
)
def update_assessment(
    assessment_id: int,
    payload: schemas.AssessmentUpdate,
    db: Session = Depends(get_db),
):
    item = db.get(models.ControlAssessment, assessment_id)

    if item is None:
        raise HTTPException(404, "Assessment not found")

    changes = payload.model_dump(exclude_unset=True)

    for field, value in changes.items():
        setattr(item, field, value)

    # Any update counts as re-assessing the control.
    item.assessed_at = models.utc_now()

    db.commit()
    db.refresh(item)

    return item


@app.delete("/assessments/{assessment_id}", status_code=204)
def delete_assessment(
    assessment_id: int,
    db: Session = Depends(get_db),
):
    item = db.get(models.ControlAssessment, assessment_id)

    if item is None:
        raise HTTPException(404, "Assessment not found")

    db.delete(item)
    db.commit()

    return None


# -----------------------------------------
# RISK REGISTER
# -----------------------------------------

@app.post(
    "/risks",
    response_model=schemas.RiskRead,
    status_code=201,
)
def create_risk(
    payload: schemas.RiskCreate,
    db: Session = Depends(get_db),
):
    item = models.Risk(**payload.model_dump())

    db.add(item)
    db.commit()
    db.refresh(item)

    return item


@app.get("/risks", response_model=list[schemas.RiskRead])
def list_risks(db: Session = Depends(get_db)):
    return db.scalars(
        select(models.Risk).order_by(models.Risk.id)
    ).all()


@app.patch("/risks/{risk_id}", response_model=schemas.RiskRead)
def update_risk(
    risk_id: int,
    payload: schemas.RiskUpdate,
    db: Session = Depends(get_db),
):
    item = db.get(models.Risk, risk_id)

    if item is None:
        raise HTTPException(404, "Risk not found")

    changes = payload.model_dump(exclude_unset=True)

    for field, value in changes.items():
        setattr(item, field, value)

    db.commit()
    db.refresh(item)

    return item


@app.delete("/risks/{risk_id}", status_code=204)
def delete_risk(
    risk_id: int,
    db: Session = Depends(get_db),
):
    item = db.get(models.Risk, risk_id)

    if item is None:
        raise HTTPException(404, "Risk not found")

    db.delete(item)
    db.commit()

    return None


# -----------------------------------------
# DASHBOARD
# -----------------------------------------

@app.get("/dashboard")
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
