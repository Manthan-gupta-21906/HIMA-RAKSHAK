"""Service for automatic and manual operator alert assignments."""

from app.models.alert import AlertActionModel
from app.models.operator_assignment import AlertAssignmentModel
from app.models.user import UserModel, UserRole
from app.repositories.alert_repository import AlertRepository
from app.repositories.operator_assignment_repository import (
    OperatorAssignmentRepository,
    ReassignmentAlertNotFoundError,
    ReassignmentAlertResolvedError,
    SameOperatorRepositoryError,
)
from app.schemas.alert import AlertActionRecord, AlertStatus


class AssignmentNotFoundError(LookupError):
    """Raised when an assignment or alert cannot be found."""


class OperatorNotEligibleError(ValueError):
    """Raised when the selected user cannot handle or view the alert."""


class AssignmentAlreadyExistsError(ValueError):
    """Raised when an alert already has a current assignment."""


class AlertAlreadyResolvedError(ValueError):
    """Raised when an attempt is made to assign a resolved alert."""


class SameOperatorAssignmentError(ValueError):
    """Raised when an alert is reassigned to its current operator."""


class AuthenticatedUserNotFoundError(LookupError):
    """Raised when the authenticated username has no database user."""


class OperatorAssignmentService:
    """Selects operators and manages current and historical assignments."""

    def __init__(
        self,
        repo: OperatorAssignmentRepository,
        alert_repo: AlertRepository | None = None,
    ) -> None:
        self._repo = repo
        self._alert_repo = alert_repo

    def assign_alert(
        self,
        *,
        alert_id: str,
        location_id: str,
    ) -> AlertAssignmentModel | None:
        """Automatically assign an alert to an eligible operator.

        Returns the existing current assignment if one already exists.
        Returns None when no eligible operator covers the location.
        """
        existing = self._repo.get_current_assignment(alert_id)
        if existing is not None:
            return existing

        candidates = self._repo.get_eligible_operators(location_id)
        if not candidates:
            return None

        workloads = self._repo.get_active_workloads(
            [candidate.user_id for candidate in candidates]
        )
        selected = min(
            candidates,
            key=lambda candidate: (workloads.get(candidate.user_id, 0), candidate.user_id),
        )
        return self._repo.create_assignment(
            alert_id=alert_id,
            operator_id=selected.user_id,
            assignment_type="automatic",
        )

    def list_assigned_alerts(
        self,
        username: str,
    ) -> list[tuple[AlertAssignmentModel, AlertActionRecord]]:
        """Return current assignments and alert records for the authenticated user."""
        user = self._repo.get_user_by_username(username)
        if user is None:
            raise AuthenticatedUserNotFoundError(
                f"Authenticated user '{username}' was not found."
            )
        rows = self._repo.list_current_assignments_for_operator(user.user_id)
        return [
            (assignment, AlertRepository._to_contract(alert_model))
            for assignment, alert_model in rows
        ]

    def get_current_assignment(
        self,
        alert_id: str,
        *,
        username: str,
        is_admin: bool,
    ) -> AlertAssignmentModel:
        """Return an assignment only when the user is authorized to view it."""
        user = self._repo.get_user_by_username(username)
        if user is None or not user.is_active:
            raise AuthenticatedUserNotFoundError(
                "The authenticated user is not available."
            )
        alert = self._repo.get_alert_model(alert_id)
        if alert is None:
            raise AssignmentNotFoundError(f"Alert '{alert_id}' not found.")
        assignment = self._repo.get_current_assignment(alert_id)
        if assignment is None:
            raise AssignmentNotFoundError(
                f"No current assignment found for alert '{alert_id}'."
            )
        if not is_admin and assignment.operator_id != user.user_id:
            raise OperatorNotEligibleError(
                "You are not authorized to view this assignment."
            )
        return assignment

    def _validate_manual_target(
        self,
        *,
        alert_id: str,
        operator_id: str,
        actor_username: str,
    ) -> tuple[UserModel, AlertActionModel, UserModel]:
        actor = self._repo.get_user_by_username(actor_username)
        if actor is None or not actor.is_active:
            raise AuthenticatedUserNotFoundError(
                "The authenticated admin account is unavailable or inactive."
            )
        if actor.role != UserRole.ADMIN.value:
            raise OperatorNotEligibleError(
                "Only administrators can manually assign or reassign alerts."
            )
        alert = self._repo.get_alert_model(alert_id, for_update=True)
        if alert is None:
            raise AssignmentNotFoundError(f"Alert '{alert_id}' not found.")
        if alert.status == AlertStatus.RESOLVED.value:
            raise AlertAlreadyResolvedError(
                f"Alert '{alert_id}' is resolved and cannot be assigned."
            )
        operator = self._repo.get_operator_for_location(operator_id, alert.location_id)
        if operator is None:
            raise OperatorNotEligibleError(
                f"Operator '{operator_id}' is not an active district operator "
                f"for location '{alert.location_id}'."
            )
        return actor, alert, operator

    def manual_assign_alert(
        self,
        *,
        alert_id: str,
        operator_id: str,
        actor_username: str,
        reason: str | None = None,
    ) -> AlertAssignmentModel:
        """Manually assign an unassigned alert to an eligible district operator."""
        actor, _alert, operator = self._validate_manual_target(
            alert_id=alert_id,
            operator_id=operator_id,
            actor_username=actor_username,
        )
        existing = self._repo.get_current_assignment(alert_id)
        if existing is not None:
            raise AssignmentAlreadyExistsError(
                f"Alert '{alert_id}' already has a current assignment."
            )
        return self._repo.create_assignment(
            alert_id=alert_id,
            operator_id=operator.user_id,
            assignment_type="manual",
            assigned_by_user_id=actor.user_id,
            reason=reason,
        )

    def reassign_alert(
        self,
        *,
        alert_id: str,
        operator_id: str,
        actor_username: str,
        reason: str | None = None,
    ) -> AlertAssignmentModel:
        """Transfer an assigned alert to another eligible district operator."""
        actor, _alert, operator = self._validate_manual_target(
            alert_id=alert_id,
            operator_id=operator_id,
            actor_username=actor_username,
        )
        existing = self._repo.get_current_assignment(alert_id)
        if existing is None:
            raise AssignmentNotFoundError(
                f"Alert '{alert_id}' has no current assignment to reassign."
            )
        if existing.operator_id == operator.user_id:
            raise SameOperatorAssignmentError(
                "The alert is already assigned to this operator."
            )
        try:
            return self._repo.reassign_alert(
                alert_id=alert_id,
                new_operator_id=operator.user_id,
                assigned_by_user_id=actor.user_id,
                reason=reason,
            )
        except ReassignmentAlertNotFoundError as exc:
            raise AssignmentNotFoundError(str(exc)) from exc
        except ReassignmentAlertResolvedError as exc:
            raise AlertAlreadyResolvedError(str(exc)) from exc
        except SameOperatorRepositoryError as exc:
            raise SameOperatorAssignmentError(str(exc)) from exc
