"""System-generated operational alerts and action history routes.

Authoritative CWC/DGRE/IMD bulletins remain isolated under /warnings.
"""

from collections.abc import Generator

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth import require_operator
from app.db.session import get_db
from app.models.alert import AlertActionModel, AlertHistoryModel  # noqa: F401
from app.repositories.alert_repository import AlertRepository
from app.schemas.alert import (
    AcknowledgeAlertRequest,
    AlertActionRecord,
    AlertHistoryListResponse,
    AlertListResponse,
    AlertStatus,
    PublicAlertHistoryListResponse,
    PublicAlertHistoryRecord,
    UpdateAlertActionRequest,
)
from app.schemas.auth import CurrentUser
from app.schemas.common import HazardType
from app.services.alert_service import (
    AlertNotFoundError,
    AlertService,
    InvalidAlertTransitionError,
)

router = APIRouter(prefix="/alerts", tags=["alerts"])


def _get_db() -> Generator[Session, None, None]:
    yield from get_db()


def get_alert_service(db: Session = Depends(_get_db)) -> AlertService:
    return AlertService(AlertRepository(db))


@router.get("", response_model=AlertListResponse, summary="List system-generated alerts")
def list_alerts(
    location_id: str | None = Query(default=None, description="Filter by location ID"),
    alert_status: AlertStatus | None = Query(
        default=None, alias="status", description="Filter by alert status"
    ),
    hazard_type: HazardType | None = Query(default=None, description="Filter by hazard type"),
    service: AlertService = Depends(get_alert_service),
) -> AlertListResponse:
    """List persisted operational alerts (publicly readable; distinct from /warnings)."""
    items = service.list_alerts(
        location_id=location_id,
        status=alert_status,
        hazard_type=hazard_type,
    )
    return AlertListResponse(total=len(items), items=items)


@router.get(
    "/{alert_id}/history",
    response_model=PublicAlertHistoryListResponse,
    summary="List public lifecycle history for an alert",
)
def get_public_alert_history(
    alert_id: str,
    service: AlertService = Depends(get_alert_service),
) -> PublicAlertHistoryListResponse:
    """Return public status transition history without exposing operator identities."""
    try:
        records = service.get_alert_history(alert_id)
    except AlertNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    items = [
        PublicAlertHistoryRecord(
            history_id=rec.history_id,
            alert_id=rec.alert_id,
            previous_status=rec.previous_status,
            new_status=rec.new_status,
            action_note=rec.action_note,
            changed_at=rec.changed_at,
        )
        for rec in records
    ]
    return PublicAlertHistoryListResponse(alert_id=alert_id, total=len(items), items=items)


@router.get(
    "/{alert_id}/history/audit",
    response_model=AlertHistoryListResponse,
    summary="List full operator audit history for an alert",
)
def get_audit_alert_history(
    alert_id: str,
    _user: CurrentUser = Depends(require_operator),
    service: AlertService = Depends(get_alert_service),
) -> AlertHistoryListResponse:
    """Return full status transition audit trail including operator identity (operators only)."""
    try:
        items = service.get_alert_history(alert_id)
    except AlertNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return AlertHistoryListResponse(alert_id=alert_id, total=len(items), items=items)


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
) -> AlertActionRecord:
    """Acknowledge a system alert and record the operator identity."""
    try:
        return service.acknowledge_alert(
            alert_id=alert_id,
            actor_username=user.username,
            note=payload.note if payload else None,
        )
    except AlertNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except InvalidAlertTransitionError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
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
    user: CurrentUser = Depends(require_operator),
    service: AlertService = Depends(get_alert_service),
) -> AlertActionRecord:
    """Update operator action status and notes for a system alert."""
    try:
        return service.update_action_status(
            alert_id=alert_id,
            status=payload.status,
            actor_username=user.username,
            action_note=payload.action_note,
        )
    except AlertNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except InvalidAlertTransitionError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
