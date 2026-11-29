"""Business logic for automatic alert escalation."""

from app.models.alert_escalation import (
    AlertEscalationModel,
    AlertSupervisorModel,
)
from app.repositories.alert_escalation_repository import (
    AlertEscalationRepository,
)


class AlertEscalationService:
    """Coordinates escalation and location supervisor management."""

    def __init__(self, repo: AlertEscalationRepository) -> None:
        self._repo = repo

    def designate_supervisor(
        self,
        *,
        user_id: str,
        location_id: str,
    ) -> AlertSupervisorModel:
        """Designate an administrator for a location."""
        return self._repo.add_supervisor(
            user_id=user_id,
            location_id=location_id,
        )

    def process_due_escalations(self) -> int:
        """Process overdue operator assignments."""
        return self._repo.process_due_escalations()

    def list_escalations(self, alert_id: str) -> list[AlertEscalationModel]:
        """Return escalation history for the specified alert."""
        return self._repo.list_escalations(alert_id)
