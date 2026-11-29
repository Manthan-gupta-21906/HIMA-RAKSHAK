"""API schemas for alert escalation."""

from datetime import datetime

from pydantic import BaseModel, Field


class SupervisorCreateRequest(BaseModel):
    """Designate an existing administrator as a location supervisor."""

    user_id: str = Field(min_length=1, max_length=64)
    location_id: str = Field(min_length=1, max_length=32)


class SupervisorRecord(BaseModel):
    """Location supervisor information."""

    id: str
    user_id: str
    location_id: str
    created_at: datetime


class EscalationRecord(BaseModel):
    """Automatic escalation history."""

    id: str
    alert_id: str
    assignment_id: str
    from_operator_id: str
    supervisor_user_id: str | None
    deadline_at: datetime
    escalated_at: datetime | None
    status: str
    reason: str
    created_at: datetime


class EscalationListResponse(BaseModel):
    """List of escalation records for an alert."""

    total: int
    items: list[EscalationRecord]
