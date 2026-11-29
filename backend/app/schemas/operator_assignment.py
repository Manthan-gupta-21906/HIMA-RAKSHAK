"""Pydantic contracts for operator alert assignments."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.alert import AlertActionRecord


class ManualAssignmentRequest(BaseModel):
    """Request to assign an alert to a district operator."""

    operator_id: str = Field(min_length=1, max_length=64)
    reason: str | None = Field(default=None, max_length=500)


class AssignmentRecord(BaseModel):
    """Current or historical operator assignment."""

    id: str
    alert_id: str
    operator_id: str
    assigned_by_user_id: str | None = None
    assignment_type: str
    is_current: bool
    assigned_at: datetime
    ended_at: datetime | None = None
    reason: str | None = None


class AssignedAlertItem(BaseModel):
    """An alert together with its assignment information."""

    assignment: AssignmentRecord
    alert: AlertActionRecord


class AssignedAlertsResponse(BaseModel):
    """List of alerts currently assigned to the authenticated operator."""

    total: int
    items: list[AssignedAlertItem]
