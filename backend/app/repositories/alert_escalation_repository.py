"""Database operations for alert escalation."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.alert import AlertActionModel
from app.models.alert_escalation import (
    AlertEscalationModel,
    AlertSupervisorModel,
)
from app.models.location import LocationModel
from app.models.operator_assignment import AlertAssignmentModel
from app.models.user import UserModel, UserRole


class SupervisorNotEligibleError(ValueError):
    """Raised when a user cannot be designated as a supervisor."""


class SupervisorAlreadyExistsError(ValueError):
    """Raised when the supervisor is already mapped to a location."""


class AlertEscalationRepository:
    """Handles supervisor mapping and escalation persistence."""

    DEADLINE_MINUTES: dict[str, int] = {
        "CRITICAL": 2,
        "HIGH": 5,
        "MEDIUM": 15,
    }

    def __init__(self, db: Session) -> None:
        self._db = db

    @staticmethod
    def _ensure_utc(dt: datetime) -> datetime:
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)

    def add_supervisor(
        self,
        *,
        user_id: str,
        location_id: str,
    ) -> AlertSupervisorModel:
        """Designate an active administrator as supervisor for a location."""
        user = self._db.get(UserModel, user_id)
        if user is None or not user.is_active or user.role != UserRole.ADMIN.value:
            raise SupervisorNotEligibleError(
                f"User '{user_id}' is not an active administrator."
            )

        location = self._db.get(LocationModel, location_id)
        if location is None:
            raise SupervisorNotEligibleError(
                f"Location '{location_id}' does not exist."
            )

        existing_stmt = select(AlertSupervisorModel).where(
            AlertSupervisorModel.user_id == user_id,
            AlertSupervisorModel.location_id == location_id,
        )
        if self._db.scalars(existing_stmt).first() is not None:
            raise SupervisorAlreadyExistsError(
                f"Supervisor '{user_id}' is already assigned to '{location_id}'."
            )

        model = AlertSupervisorModel(
            id=f"sup-{uuid4().hex[:12]}",
            user_id=user_id,
            location_id=location_id,
            created_at=datetime.now(UTC),
        )
        self._db.add(model)
        self._db.commit()
        self._db.refresh(model)
        return model

    def _get_active_supervisor_id(self, location_id: str) -> str | None:
        stmt = (
            select(AlertSupervisorModel.user_id)
            .join(UserModel, UserModel.user_id == AlertSupervisorModel.user_id)
            .where(
                AlertSupervisorModel.location_id == location_id,
                UserModel.is_active.is_(True),
                UserModel.role == UserRole.ADMIN.value,
            )
            .order_by(AlertSupervisorModel.created_at.asc(), UserModel.user_id.asc())
        )
        return self._db.scalars(stmt).first()

    def cancel_obsolete_escalations(self) -> int:
        """Cancel pending escalations when an alert is acknowledged or reassigned."""
        stmt = (
            select(
                AlertEscalationModel,
                AlertAssignmentModel,
                AlertActionModel,
            )
            .join(
                AlertAssignmentModel,
                AlertAssignmentModel.id == AlertEscalationModel.assignment_id,
            )
            .join(
                AlertActionModel,
                AlertActionModel.alert_id == AlertEscalationModel.alert_id,
            )
            .where(
                AlertEscalationModel.status == "awaiting_supervisor",
            )
        )
        rows = self._db.execute(stmt).all()
        cancelled = 0
        for escalation, assignment, alert in rows:
            if (
                not assignment.is_current
                or alert.status != "active"
                or alert.acknowledged_at is not None
            ):
                escalation.status = "cancelled"
                cancelled += 1
        if cancelled:
            self._db.commit()
        return cancelled

    def process_due_escalations(self, *, now: datetime | None = None) -> int:
        """Create or resolve escalations for overdue unacknowledged assignments."""
        current_time = self._ensure_utc(now or datetime.now(UTC))
        self.cancel_obsolete_escalations()

        updated_count = 0

        # Promote awaiting_supervisor records once a supervisor becomes available.
        awaiting_stmt = (
            select(AlertEscalationModel, AlertActionModel)
            .join(
                AlertActionModel,
                AlertActionModel.alert_id == AlertEscalationModel.alert_id,
            )
            .where(AlertEscalationModel.status == "awaiting_supervisor")
        )
        for escalation, alert in self._db.execute(awaiting_stmt).all():
            supervisor_id = self._get_active_supervisor_id(alert.location_id)
            if supervisor_id is not None:
                escalation.supervisor_user_id = supervisor_id
                escalation.status = "escalated"
                escalation.escalated_at = current_time
                updated_count += 1

        # Evaluate current unacknowledged active assignments.
        due_stmt = (
            select(AlertAssignmentModel, AlertActionModel)
            .join(
                AlertActionModel,
                AlertActionModel.alert_id == AlertAssignmentModel.alert_id,
            )
            .where(
                AlertAssignmentModel.is_current.is_(True),
                AlertActionModel.status == "active",
                AlertActionModel.acknowledged_at.is_(None),
                AlertActionModel.priority_level.in_(tuple(self.DEADLINE_MINUTES.keys())),
            )
        )
        for assignment, alert in self._db.execute(due_stmt).all():
            existing = self._db.scalars(
                select(AlertEscalationModel).where(
                    AlertEscalationModel.assignment_id == assignment.id
                )
            ).first()
            if existing is not None:
                continue

            deadline_minutes = self.DEADLINE_MINUTES[alert.priority_level]
            deadline_at = self._ensure_utc(assignment.assigned_at) + timedelta(
                minutes=deadline_minutes
            )
            if current_time < deadline_at:
                continue

            supervisor_id = self._get_active_supervisor_id(alert.location_id)
            if supervisor_id is not None:
                esc_status = "escalated"
                escalated_at: datetime | None = current_time
            else:
                esc_status = "awaiting_supervisor"
                escalated_at = None

            self._db.add(
                AlertEscalationModel(
                    id=f"esc-{uuid4().hex[:12]}",
                    alert_id=alert.alert_id,
                    assignment_id=assignment.id,
                    from_operator_id=assignment.operator_id,
                    supervisor_user_id=supervisor_id,
                    deadline_at=deadline_at,
                    escalated_at=escalated_at,
                    status=esc_status,
                    reason=(
                        f"{alert.priority_level} alert was not acknowledged within "
                        f"{deadline_minutes} minutes."
                    ),
                    created_at=current_time,
                )
            )
            updated_count += 1

        if updated_count > 0:
            self._db.commit()
        return updated_count

    def list_escalations(self, alert_id: str) -> list[AlertEscalationModel]:
        """List escalation records for an alert ordered newest-first."""
        stmt = (
            select(AlertEscalationModel)
            .where(AlertEscalationModel.alert_id == alert_id)
            .order_by(AlertEscalationModel.created_at.desc())
        )
        return list(self._db.scalars(stmt).all())
