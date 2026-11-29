"""Repository for operator location coverage and alert assignments."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.alert import AlertActionModel
from app.models.operator_assignment import (
    AlertAssignmentModel,
    OperatorLocationAssignmentModel,
)
from app.models.user import UserModel, UserRole


class ReassignmentAlertNotFoundError(LookupError):
    """Raised when the alert or its current assignment does not exist."""


class ReassignmentAlertResolvedError(ValueError):
    """Raised when attempting to reassign an already-resolved alert."""


class SameOperatorRepositoryError(ValueError):
    """Raised when reassigning an alert to its current operator."""


class OperatorAssignmentRepository:
    """Database operations for automatic operator assignment."""

    ACTIVE_ALERT_STATUSES = (
        "active",
        "acknowledged",
        "in_progress",
    )
    ELIGIBLE_ROLES = (
        UserRole.DISTRICT_OPERATOR.value,
        UserRole.ADMIN.value,
    )

    def __init__(self, db: Session) -> None:
        self._db = db

    def get_current_assignment(
        self,
        alert_id: str,
    ) -> AlertAssignmentModel | None:
        """Return the current assignment for an alert, if one exists."""
        stmt = select(AlertAssignmentModel).where(
            AlertAssignmentModel.alert_id == alert_id,
            AlertAssignmentModel.is_current.is_(True),
        )
        return self._db.scalars(stmt).first()

    def get_eligible_operators(
        self,
        location_id: str,
    ) -> list[UserModel]:
        """Return active operators/admins mapped to the given location."""
        stmt = (
            select(UserModel)
            .join(
                OperatorLocationAssignmentModel,
                OperatorLocationAssignmentModel.operator_id == UserModel.user_id,
            )
            .where(
                OperatorLocationAssignmentModel.location_id == location_id,
                UserModel.is_active.is_(True),
                UserModel.role.in_(self.ELIGIBLE_ROLES),
            )
            .order_by(UserModel.user_id.asc())
        )
        return list(self._db.scalars(stmt).all())

    def get_active_workloads(
        self,
        operator_ids: list[str],
    ) -> dict[str, int]:
        """Count current unresolved alert assignments per operator."""
        workloads = {operator_id: 0 for operator_id in operator_ids}
        if not operator_ids:
            return workloads

        stmt = (
            select(
                AlertAssignmentModel.operator_id,
                func.count(AlertAssignmentModel.id),
            )
            .join(
                AlertActionModel,
                AlertActionModel.alert_id == AlertAssignmentModel.alert_id,
            )
            .where(
                AlertAssignmentModel.operator_id.in_(operator_ids),
                AlertAssignmentModel.is_current.is_(True),
                AlertActionModel.status.in_(self.ACTIVE_ALERT_STATUSES),
            )
            .group_by(AlertAssignmentModel.operator_id)
        )
        for operator_id, count in self._db.execute(stmt).all():
            workloads[operator_id] = int(count)
        return workloads

    def create_assignment(
        self,
        *,
        alert_id: str,
        operator_id: str,
        assignment_type: str = "automatic",
        assigned_by_user_id: str | None = None,
        reason: str | None = None,
    ) -> AlertAssignmentModel:
        """Persist a new current assignment for an alert."""
        model = AlertAssignmentModel(
            id=f"asgn-{uuid4().hex[:12]}",
            alert_id=alert_id,
            operator_id=operator_id,
            assigned_by_user_id=assigned_by_user_id,
            assignment_type=assignment_type,
            is_current=True,
            assigned_at=datetime.now(UTC),
            reason=reason,
        )
        self._db.add(model)
        self._db.commit()
        self._db.refresh(model)
        return model

    def get_user_by_username(self, username: str) -> UserModel | None:
        """Find a database user using the username from the JWT."""
        stmt = select(UserModel).where(UserModel.username == username)
        return self._db.scalars(stmt).first()

    def get_alert_model(
        self,
        alert_id: str,
        *,
        for_update: bool = False,
    ) -> AlertActionModel | None:
        """Find the database alert model, optionally locking the row."""
        stmt = select(AlertActionModel).where(AlertActionModel.alert_id == alert_id)
        if for_update:
            stmt = stmt.with_for_update()
        return self._db.scalars(stmt).first()

    def get_operator_for_location(
        self,
        operator_id: str,
        location_id: str,
    ) -> UserModel | None:
        """Return an active district operator covering the alert location."""
        stmt = (
            select(UserModel)
            .join(
                OperatorLocationAssignmentModel,
                OperatorLocationAssignmentModel.operator_id == UserModel.user_id,
            )
            .where(
                UserModel.user_id == operator_id,
                UserModel.is_active.is_(True),
                UserModel.role == UserRole.DISTRICT_OPERATOR.value,
                OperatorLocationAssignmentModel.location_id == location_id,
            )
        )
        return self._db.scalars(stmt).first()

    def list_current_assignments_for_operator(
        self,
        operator_id: str,
    ) -> list[tuple[AlertAssignmentModel, AlertActionModel]]:
        """Return current assignments and their corresponding alerts."""
        stmt = (
            select(AlertAssignmentModel, AlertActionModel)
            .join(
                AlertActionModel,
                AlertActionModel.alert_id == AlertAssignmentModel.alert_id,
            )
            .where(
                AlertAssignmentModel.operator_id == operator_id,
                AlertAssignmentModel.is_current.is_(True),
            )
            .order_by(AlertAssignmentModel.assigned_at.desc())
        )
        return [
            (assignment, alert)
            for assignment, alert in self._db.execute(stmt).all()
        ]

    def reassign_alert(
        self,
        *,
        alert_id: str,
        new_operator_id: str,
        assigned_by_user_id: str,
        reason: str | None = None,
    ) -> AlertAssignmentModel:
        """Atomically transfer an alert while preserving assignment history."""
        now = datetime.now(UTC)
        try:
            alert_stmt = (
                select(AlertActionModel)
                .where(AlertActionModel.alert_id == alert_id)
                .with_for_update()
            )
            alert = self._db.scalars(alert_stmt).first()
            if alert is None:
                raise ReassignmentAlertNotFoundError(f"Alert '{alert_id}' not found.")
            if alert.status == "resolved":
                raise ReassignmentAlertResolvedError(
                    f"Alert '{alert_id}' is already resolved."
                )

            assignment_stmt = (
                select(AlertAssignmentModel)
                .where(
                    AlertAssignmentModel.alert_id == alert_id,
                    AlertAssignmentModel.is_current.is_(True),
                )
                .with_for_update()
            )
            current_assignments = list(self._db.scalars(assignment_stmt).all())
            if not current_assignments:
                raise ReassignmentAlertNotFoundError(
                    f"Alert '{alert_id}' has no current assignment to reassign."
                )
            if any(
                existing.operator_id == new_operator_id
                for existing in current_assignments
            ):
                raise SameOperatorRepositoryError(
                    "The alert is already assigned to this operator."
                )

            for existing in current_assignments:
                existing.is_current = False
                existing.ended_at = now

            model = AlertAssignmentModel(
                id=f"asgn-{uuid4().hex[:12]}",
                alert_id=alert_id,
                operator_id=new_operator_id,
                assigned_by_user_id=assigned_by_user_id,
                assignment_type="manual",
                is_current=True,
                assigned_at=now,
                reason=reason,
            )
            self._db.add(model)
            self._db.commit()
            self._db.refresh(model)
            return model
        except Exception:
            self._db.rollback()
            raise
