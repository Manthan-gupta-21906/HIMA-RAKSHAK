"""Service layer for system-generated alerts, recommendations, and action history."""

from datetime import UTC, datetime
from uuid import uuid4

from app.repositories.alert_repository import AlertRepository
from app.schemas.alert import AlertActionRecord, AlertHistoryRecord, AlertStatus
from app.schemas.common import HazardType, PredictionStatus, RiskClass
from app.schemas.exposure import PriorityAssessment
from app.schemas.risk import RiskAssessmentContract


class AlertNotFoundError(LookupError):
    """Raised when an alert ID does not exist."""


class InvalidAlertTransitionError(ValueError):
    """Raised when an alert status transition violates the lifecycle state machine."""


ALLOWED_TRANSITIONS: dict[AlertStatus, set[AlertStatus]] = {
    AlertStatus.ACTIVE: {AlertStatus.ACKNOWLEDGED},
    AlertStatus.ACKNOWLEDGED: {AlertStatus.IN_PROGRESS},
    AlertStatus.IN_PROGRESS: {AlertStatus.RESOLVED},
    AlertStatus.RESOLVED: set(),
}


class AlertService:
    """Generates, deduplicates, updates, and resolves operational alerts."""

    REQUIRED_SAFE_VERIFICATIONS = 2

    def __init__(self, repo: AlertRepository) -> None:
        self._repo = repo

    @staticmethod
    def _validate_transition(current: AlertStatus, target: AlertStatus) -> None:
        if target not in ALLOWED_TRANSITIONS.get(current, set()):
            raise InvalidAlertTransitionError(
                f"Transition from '{current.value}' to '{target.value}' is not allowed."
            )

    @staticmethod
    def _build_recommendation(
        hazard_type: HazardType, priority: PriorityAssessment
    ) -> str:
        if hazard_type == HazardType.FLOOD:
            if priority.priority_level in {"CRITICAL", "HIGH"}:
                return (
                    "Activate river gauge watch, inspect low-lying drainage/bridges, "
                    "and pre-position SDRF flood response teams."
                )
            return "Maintain routine rainfall and river gauge monitoring."
        if priority.priority_level in {"CRITICAL", "HIGH"}:
            return (
                "Restrict high-altitude corridor movement, verify snowpack stability, "
                "and alert avalanche control posts."
            )
        return "Maintain snowpack and weather watch; note readiness/coverage constraints."

    def generate_for_assessment(
        self,
        assessment: RiskAssessmentContract,
        priority: PriorityAssessment,
    ) -> AlertActionRecord | None:
        """Create, update, or verify-resolve an operational alert for a hazard assessment."""
        if (
            assessment.prediction_status == PredictionStatus.UNSUPPORTED
            or assessment.risk_class == RiskClass.UNSUPPORTED
            or priority.prediction_status == PredictionStatus.UNSUPPORTED
            or priority.hazard_risk_class == RiskClass.UNSUPPORTED
        ):
            return None

        existing = self._repo.find_active_alert(
            assessment.location_id, assessment.hazard_type
        )

        if priority.priority_level in {"MEDIUM", "HIGH", "CRITICAL"}:
            title = (
                f"{priority.priority_level} {assessment.hazard_type.value.title()} Alert — "
                f"{assessment.location_id}"
            )
            recommendation = self._build_recommendation(assessment.hazard_type, priority)
            explanation = list(priority.explanation)

            if existing is not None:
                return self._repo.update_alert(
                    existing.alert_id,
                    risk_id=assessment.risk_id,
                    priority_level=priority.priority_level,
                    priority_score=priority.priority_score,
                    title=title,
                    recommendation=recommendation,
                    explanation=explanation,
                    safe_verification_count=0,
                )

            record = AlertActionRecord(
                alert_id=f"alert-{assessment.hazard_type.value}-{uuid4().hex[:10]}",
                location_id=assessment.location_id,
                hazard_type=assessment.hazard_type,
                risk_id=assessment.risk_id,
                priority_level=priority.priority_level,
                priority_score=priority.priority_score,
                title=title,
                recommendation=recommendation,
                explanation=explanation,
                status=AlertStatus.ACTIVE,
                safe_verification_count=0,
                is_official_warning=False,
                created_at=datetime.now(UTC),
            )
            return self._repo.create(record)

        # Safe (LOW) risk: resolve active alert only after verified READY evaluations.
        if existing is None:
            return None

        is_verified_safe = (
            assessment.prediction_status == PredictionStatus.READY
            and priority.prediction_status == PredictionStatus.READY
        )
        if not is_verified_safe:
            return existing

        next_safe_count = existing.safe_verification_count + 1
        if next_safe_count >= self.REQUIRED_SAFE_VERIFICATIONS:
            return self._repo.update_alert(
                existing.alert_id,
                risk_id=assessment.risk_id,
                status=AlertStatus.RESOLVED,
                safe_verification_count=next_safe_count,
                action_note=(
                    existing.action_note
                    or "Auto-resolved after verified safe risk evaluations."
                ),
            )

        return self._repo.update_alert(
            existing.alert_id,
            risk_id=assessment.risk_id,
            safe_verification_count=next_safe_count,
        )

    def list_alerts(
        self,
        location_id: str | None = None,
        status: AlertStatus | None = None,
        hazard_type: HazardType | None = None,
    ) -> list[AlertActionRecord]:
        return self._repo.list_alerts(
            location_id=location_id,
            status=status,
            hazard_type=hazard_type,
        )

    def get_alert_history(self, alert_id: str) -> list[AlertHistoryRecord]:
        """Return chronological history for an alert, raising if the alert does not exist."""
        if self._repo.get_by_id(alert_id) is None:
            raise AlertNotFoundError(f"Alert '{alert_id}' not found.")
        return self._repo.list_history(alert_id)

    def acknowledge_alert(
        self,
        alert_id: str,
        actor_username: str,
        note: str | None = None,
    ) -> AlertActionRecord:
        existing = self._repo.get_by_id(alert_id)
        if existing is None:
            raise AlertNotFoundError(f"Alert '{alert_id}' not found.")
        self._validate_transition(existing.status, AlertStatus.ACKNOWLEDGED)
        effective_note = note if note is not None else existing.action_note
        updated = self._repo.update_status(
            alert_id,
            AlertStatus.ACKNOWLEDGED,
            changed_by=actor_username,
            acknowledged_by=actor_username,
            acknowledged_at=datetime.now(UTC),
            action_note=effective_note,
        )
        assert updated is not None
        return updated

    def update_action_status(
        self,
        alert_id: str,
        status: AlertStatus,
        *,
        actor_username: str = "operator",
        action_note: str | None = None,
    ) -> AlertActionRecord:
        existing = self._repo.get_by_id(alert_id)
        if existing is None:
            raise AlertNotFoundError(f"Alert '{alert_id}' not found.")
        self._validate_transition(existing.status, status)
        effective_note = action_note if action_note is not None else existing.action_note
        updated = self._repo.update_status(
            alert_id,
            status,
            changed_by=actor_username,
            action_note=effective_note,
        )
        assert updated is not None
        return updated
