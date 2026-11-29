"""Database models for location supervisors and automatic alert escalation."""

from datetime import UTC, datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AlertSupervisorModel(Base):
    """Maps a designated administrator to locations they supervise."""

    __tablename__ = "alert_supervisors"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "location_id",
            name="uq_alert_supervisor_location",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("users.user_id"),
        nullable=False,
        index=True,
    )
    location_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("locations.location_id"),
        nullable=False,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )


class AlertEscalationModel(Base):
    """Tracks escalation deadlines and supervisor escalation outcomes."""

    __tablename__ = "alert_escalations"
    __table_args__ = (
        UniqueConstraint(
            "assignment_id",
            name="uq_alert_escalation_assignment",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    alert_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("alerts.alert_id"),
        nullable=False,
        index=True,
    )
    assignment_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("alert_assignments.id"),
        nullable=False,
        index=True,
    )
    from_operator_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("users.user_id"),
        nullable=False,
        index=True,
    )
    supervisor_user_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("users.user_id"),
        nullable=True,
        index=True,
    )
    deadline_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )
    escalated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="escalated",
        index=True,
    )
    reason: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        index=True,
    )
