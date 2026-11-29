"""System-generated operational alerts and action history routes.

Authoritative CWC/DGRE/IMD bulletins remain isolated under /warnings.
"""

from collections.abc import Generator

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth import require_admin, require_operator
from app.db.session import get_db
from app.models.alert import AlertActionModel  # noqa: F401
from app.models.operator_assignment import AlertAssignmentModel
from app.models.user import UserRole
from app.repositories.alert_repository import AlertRepository
from app.repositories.notification_repository import NotificationRepository
from app.repositories.operator_assignment_repository import (
    OperatorAssignmentRepository,
)
from app.schemas.alert import (
    AcknowledgeAlertRequest,
    AlertActionRecord,
    AlertListResponse,
    AlertStatus,
    UpdateAlertActionRequest,
)
from app.schemas.auth import CurrentUser
from app.schemas.common import HazardType
from app.schemas.operator_assignment import (
    AssignedAlertItem,
    AssignedAlertsResponse,
    AssignmentRecord,
    ManualAssignmentRequest,
)
from app.services.alert_service import AlertNotFoundError, AlertService
from app.services.notification_service import NotificationService
from app.services.operator_assignment_service import (
    AlertAlreadyResolvedError,
    AssignmentAlreadyExistsError,
    AssignmentNotFoundError,
    AuthenticatedUserNotFoundError,
    OperatorAssignmentService,
    OperatorNotEligibleError,
    SameOperatorAssignmentError,
)

router = APIRouter(prefix="/alerts", tags=["alerts"])


def _get_db() -> Generator[Session, None, None]:
    yield from get_db()


def get_alert_service(db: Session = Depends(_get_db)) -> AlertService:
    alert_repository = AlertRepository(db)
    assignment_repository = OperatorAssignmentRepository(db)
    assignment_service = OperatorAssignmentService(assignment_repository)
    notification_repository = NotificationRepository(db)
    notification_service = NotificationService(repo=notification_repository)
    return AlertService(
        repo=alert_repository,
        assignment_service=assignment_service,
        notification_service=notification_service,
    )


def get_operator_assignment_service(
    db: Session = Depends(_get_db),
) -> OperatorAssignmentService:
    assignment_repository = OperatorAssignmentRepository(db)
    alert_repository = AlertRepository(db)
    return OperatorAssignmentService(
        repo=assignment_repository,
        alert_repo=alert_repository,
    )


def _assignment_to_record(
    assignment: AlertAssignmentModel,
) -> AssignmentRecord:
    return AssignmentRecord(
        id=assignment.id,
        alert_id=assignment.alert_id,
        operator_id=assignment.operator_id,
        assigned_by_user_id=assignment.assigned_by_user_id,
        assignment_type=assignment.assignment_type,
        is_current=assignment.is_current,
        assigned_at=assignment.assigned_at,
        ended_at=assignment.ended_at,
        reason=assignment.reason,
    )


@router.get("", response_model=AlertListResponse, summary="List system-generated alerts")
def list_alerts(
    location_id: str | None = Query(default=None, description="Filter by location ID"),
    alert_status: AlertStatus | None = Query(
        default=None, alias="status", description="Filter by alert status"
    ),
    hazard_type: HazardType | None = Query(default=None, description="Filter by hazard type"),
    service: AlertService = Depends(get_alert_service),
) -> AlertListResponse:
    """List persisted operational alerts publicly."""
    items = service.list_alerts(
        location_id=location_id,
        status=alert_status,
        hazard_type=hazard_type,
    )
    return AlertListResponse(total=len(items), items=items)


@router.get(
    "/assigned-to-me",
    response_model=AssignedAlertsResponse,
    summary="List alerts assigned to the current operator",
)
def list_assigned_alerts(
    user: CurrentUser = Depends(require_operator),
    service: OperatorAssignmentService = Depends(get_operator_assignment_service),
) -> AssignedAlertsResponse:
    """Return current assignments belonging to the authenticated user."""
    try:
        rows = service.list_assigned_alerts(user.username)
        items = [
            AssignedAlertItem(
                assignment=_assignment_to_record(assignment),
                alert=alert,
            )
            for assignment, alert in rows
            if alert is not None
        ]
        return AssignedAlertsResponse(total=len(items), items=items)
    except AuthenticatedUserNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc


@router.get(
    "/{alert_id}/assignment",
    response_model=AssignmentRecord,
    summary="View the current assignment for an alert",
)
def get_alert_assignment(
    alert_id: str,
    user: CurrentUser = Depends(require_operator),
    service: OperatorAssignmentService = Depends(get_operator_assignment_service),
) -> AssignmentRecord:
    """Return an assignment only to an admin or its assigned operator."""
    try:
        assignment = service.get_current_assignment(
            alert_id,
            username=user.username,
            is_admin=(user.role == UserRole.ADMIN),
        )
        return _assignment_to_record(assignment)
    except AssignmentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except AuthenticatedUserNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc
    except OperatorNotEligibleError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc


@router.post(
    "/{alert_id}/assign",
    response_model=AssignmentRecord,
    status_code=status.HTTP_201_CREATED,
    summary="Manually assign an alert to an operator",
)
def assign_alert_manually(
    alert_id: str,
    payload: ManualAssignmentRequest,
    user: CurrentUser = Depends(require_admin),
    service: OperatorAssignmentService = Depends(get_operator_assignment_service),
) -> AssignmentRecord:
    """Assign an unassigned alert to an active district operator for its location."""
    try:
        assignment = service.manual_assign_alert(
            alert_id=alert_id,
            operator_id=payload.operator_id,
            actor_username=user.username,
            reason=payload.reason,
        )
        return _assignment_to_record(assignment)
    except AuthenticatedUserNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc
    except AssignmentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except (AlertAlreadyResolvedError, AssignmentAlreadyExistsError) as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except OperatorNotEligibleError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.post(
    "/{alert_id}/reassign",
    response_model=AssignmentRecord,
    summary="Reassign an alert to another operator",
)
def reassign_alert_manually(
    alert_id: str,
    payload: ManualAssignmentRequest,
    user: CurrentUser = Depends(require_admin),
    service: OperatorAssignmentService = Depends(get_operator_assignment_service),
) -> AssignmentRecord:
    """Transfer an alert to another active district operator, preserving history."""
    try:
        assignment = service.reassign_alert(
            alert_id=alert_id,
            operator_id=payload.operator_id,
            actor_username=user.username,
            reason=payload.reason,
        )
        return _assignment_to_record(assignment)
    except AuthenticatedUserNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc
    except AssignmentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except (AlertAlreadyResolvedError, SameOperatorAssignmentError) as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except OperatorNotEligibleError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.post(
    "/{alert_id}/acknowledge",
    response_model=AlertActionRecord,
    summary="Acknowledge an operational alert",
)
def acknowledge_alert(
    alert_id: str,
    payload: AcknowledgeAlertRequest | None = None,
    user: CurrentUser = Depends(require_operator),
    service: AlertService = Depends(get_alert_service),
    assignment_service: OperatorAssignmentService = Depends(
        get_operator_assignment_service
    ),
) -> AlertActionRecord:
    """Acknowledge an alert only if the user is its assigned operator or an admin."""
    try:
        if user.role != UserRole.ADMIN:
            assignment_service.get_current_assignment(
                alert_id,
                username=user.username,
                is_admin=False,
            )
        return service.acknowledge_alert(
            alert_id=alert_id,
            actor_username=user.username,
            note=payload.note if payload else None,
        )
    except (AlertNotFoundError, AssignmentNotFoundError) as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except AuthenticatedUserNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc
    except OperatorNotEligibleError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc


@router.patch(
    "/{alert_id}/action",
    response_model=AlertActionRecord,
    summary="Update action status on an alert",
)
def update_alert_action(
    alert_id: str,
    payload: UpdateAlertActionRequest,
    _user: CurrentUser = Depends(require_operator),
    service: AlertService = Depends(get_alert_service),
) -> AlertActionRecord:
    """Update operator action status and notes for a system alert."""
    try:
        return service.update_action_status(
            alert_id=alert_id,
            status=payload.status,
            action_note=payload.action_note,
        )
    except AlertNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
