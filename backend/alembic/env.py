"""Alembic migration environment."""

from sqlalchemy import engine_from_config, pool

from alembic import context
from app.config import get_settings
from app.db.base import Base
from app.models.alert import AlertActionModel  # noqa: F401
from app.models.alert_escalation import (  # noqa: F401
    AlertEscalationModel,
    AlertSupervisorModel,
)
from app.models.location import LocationModel  # noqa: F401
from app.models.notification import (  # noqa: F401
    NotificationDeliveryModel,
    NotificationOTPModel,
    NotificationSubscriptionModel,
)
from app.models.observation import ObservationModel  # noqa: F401
from app.models.official_warning import OfficialWarningModel  # noqa: F401
from app.models.operator_assignment import (  # noqa: F401
    AlertAssignmentModel,
    OperatorLocationAssignmentModel,
)
from app.models.risk_assessment import RiskAssessmentModel  # noqa: F401
from app.models.source import SourceModel  # noqa: F401
from app.models.user import UserModel  # noqa: F401

config = context.config
if not config.get_main_option("sqlalchemy.url"):
    config.set_main_option("sqlalchemy.url", get_settings().database_url)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
