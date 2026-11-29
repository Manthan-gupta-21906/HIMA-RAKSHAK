"""SQLAlchemy ORM model registry."""

from app.models.alert import AlertActionModel
from app.models.alert_escalation import (
    AlertEscalationModel,
    AlertSupervisorModel,
)
from app.models.location import LocationModel
from app.models.notification import (
    NotificationDeliveryModel,
    NotificationOTPModel,
    NotificationSubscriptionModel,
)
from app.models.observation import ObservationModel
from app.models.official_warning import OfficialWarningModel
from app.models.operator_assignment import (
    AlertAssignmentModel,
    OperatorLocationAssignmentModel,
)
from app.models.risk_assessment import RiskAssessmentModel
from app.models.source import SourceModel
from app.models.user import UserModel

__all__ = [
    "AlertActionModel",
    "AlertAssignmentModel",
    "AlertEscalationModel",
    "AlertSupervisorModel",
    "LocationModel",
    "NotificationDeliveryModel",
    "NotificationOTPModel",
    "NotificationSubscriptionModel",
    "ObservationModel",
    "OfficialWarningModel",
    "OperatorLocationAssignmentModel",
    "RiskAssessmentModel",
    "SourceModel",
    "UserModel",
]
