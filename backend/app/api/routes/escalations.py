"""Administrative APIs for supervisors and alert escalation history."""

from collections.abc import Generator

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth import require_admin
from app.db.session import get_db
from app.repositories.alert_escalation_repository import (
    AlertEscalationRepository,
    SupervisorAlreadyExistsError,
    SupervisorNotEligibleError,
)
from app.schemas.alert_escalation import (
    EscalationListResponse,
    EscalationRecord,
    SupervisorCreateRequest,
    SupervisorRecord,
)
from app.schemas.auth import CurrentUser
from app.services.alert_escalation_service import AlertEscalationService

router = APIRouter(prefix="/escalations", tags=["escalations"])


def _get_db() -> Generator[Session, None, None]:
    yield from get_db()


def get_escalation_service(
    db: Session = Depends(_get_db),
) -> AlertEscalationService:
    return AlertEscalationService(AlertEscalationRepository(db))


@router.post(
    "/supervisors",
    response_model=SupervisorRecord,
    status_code=status.HTTP_201_CREATED,
    summary="Designate an administrator as a location supervisor",
)
def designate_supervisor(
    payload: SupervisorCreateRequest,
    _user: CurrentUser = Depends(require_admin),
    service: AlertEscalationService = Depends(get_escalation_service),
) -> SupervisorRecord:
    """Map an active administrator to supervise escalations for a location."""
    try:
        supervisor = service.designate_supervisor(
            user_id=payload.user_id,
            location_id=payload.location_id,
        )
        return SupervisorRecord(
            id=supervisor.id,
            user_id=supervisor.user_id,
            location_id=supervisor.location_id,
            created_at=supervisor.created_at,
        )
    except SupervisorAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except SupervisorNotEligibleError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.get(
    "/alerts/{alert_id}",
    response_model=EscalationListResponse,
    summary="List escalation history for an alert",
)
def list_alert_escalations(
    alert_id: str,
    _user: CurrentUser = Depends(require_admin),
    service: AlertEscalationService = Depends(get_escalation_service),
) -> EscalationListResponse:
    """Return escalation records for the specified alert."""
    rows = service.list_escalations(alert_id)
    items = [
        EscalationRecord(
            id=row.id,
            alert_id=row.alert_id,
            assignment_id=row.assignment_id,
            from_operator_id=row.from_operator_id,
            supervisor_user_id=row.supervisor_user_id,
            deadline_at=row.deadline_at,
            escalated_at=row.escalated_at,
            status=row.status,
            reason=row.reason,
            created_at=row.created_at,
        )
        for row in rows
    ]
    return EscalationListResponse(total=len(items), items=items)
