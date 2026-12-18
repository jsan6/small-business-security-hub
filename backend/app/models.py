
from datetime import date, datetime, timezone

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def utc_now():
    return datetime.now(timezone.utc)


class Asset(Base):
    __tablename__ = "assets"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True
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
        DateTime(timezone=True),
        default=utc_now,
        nullable=False
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False
    )


class ControlAssessment(Base):
    __tablename__ = "control_assessments"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True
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
        DateTime(timezone=True), default=utc_now
    )


class Risk(Base):
    __tablename__ = "risks"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True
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
        DateTime(timezone=True), default=utc_now
    )


class RemediationAction(Base):
    __tablename__ = "remediation_actions"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True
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
    # when a risk is deleted (SQLite does not enforce ON DELETE by default).
    risk_id: Mapped[int | None] = mapped_column(
        ForeignKey("risks.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    control_key: Mapped[str | None] = mapped_column(
        String(40), index=True, nullable=True
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
