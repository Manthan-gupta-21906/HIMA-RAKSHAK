"""Tests for NotificationRepository subscription and delivery operations."""

from datetime import UTC, datetime
from pathlib import Path

from alembic import command
from alembic.config import Config

from app.db.session import create_db_engine, get_session_factory
from app.models import AlertActionModel, LocationModel
from app.repositories.notification_repository import NotificationRepository
from app.schemas.common import HazardType
from app.schemas.notification import (
    BrowserNotificationSubscribeRequest,
    DeliveryStatus,
    NotificationChannel,
    SMSNotificationSubscribeRequest,
)

BACKEND_DIR = Path(__file__).resolve().parents[2]


def test_notification_repository_lifecycle(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'notif_repo.db'}"
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    engine = create_db_engine(db_url)
    factory = get_session_factory(engine)
    now = datetime.now(UTC)

    with factory() as db:
        db.add(
            LocationModel(
                location_id="JK-KAT-01",
                name="Katra — Trikuta Foothills",
                admin_unit="Reasi District, J&K",
                latitude=32.9916,
                longitude=74.9318,
                geom={"type": "Point", "coordinates": [74.9318, 32.9916]},
                supported_hazards=["flood", "avalanche"],
                coverage_status="supported",
                coverage_note="Test location",
                is_demo_fixture=True,
                provenance="test",
            )
        )
        db.add(
            AlertActionModel(
                alert_id="alert-flood-katra-1",
                location_id="JK-KAT-01",
                hazard_type="flood",
                priority_level="HIGH",
                priority_score=0.82,
                title="HIGH Flood Alert — JK-KAT-01",
                recommendation="Monitor drainage",
                explanation=["High rainfall"],
                status="active",
                is_official_warning=False,
                created_at=now,
            )
        )
        db.commit()

        repo = NotificationRepository(db)

        browser_sub = repo.create_subscription(
            BrowserNotificationSubscribeRequest(
                location_id="JK-KAT-01",
                hazard_types=[HazardType.FLOOD, HazardType.AVALANCHE],
                consent_given=True,
                push_subscription={
                    "endpoint": "https://push.example/sub/1",
                    "p256dh": "key-p256dh",
                    "auth": "key-auth",
                },
            ),
            NotificationChannel.BROWSER,
        )
        assert browser_sub.is_active is True
        assert repo.get_subscription(browser_sub.subscription_id) is not None

        sms_sub = repo.create_subscription(
            SMSNotificationSubscribeRequest(
                location_id="JK-KAT-01",
                hazard_types=[HazardType.FLOOD],
                phone_number="+919876543210",
                consent_given=True,
            ),
            NotificationChannel.SMS,
        )
        # SMS remains inactive until verified
        assert sms_sub.is_active is False
        assert len(repo.list_active_subscriptions("JK-KAT-01", HazardType.FLOOD)) == 1

        verified_sms = repo.mark_phone_verified(sms_sub.subscription_id)
        assert verified_sms is not None
        assert verified_sms.is_active is True
        assert verified_sms.phone_verified_at is not None
        assert len(repo.list_active_subscriptions("JK-KAT-01", HazardType.FLOOD)) == 2
        assert len(repo.list_active_subscriptions("JK-KAT-01", HazardType.AVALANCHE)) == 1

        # Delivery creation & deduplication
        delivery = repo.create_delivery(
            subscription_id=browser_sub.subscription_id,
            alert_id="alert-flood-katra-1",
            channel=NotificationChannel.BROWSER,
            event_key="created:HIGH",
        )
        assert delivery is not None
        assert delivery.status == "pending"

        dup = repo.create_delivery(
            subscription_id=browser_sub.subscription_id,
            alert_id="alert-flood-katra-1",
            channel=NotificationChannel.BROWSER,
            event_key="created:HIGH",
        )
        assert dup is None

        sent = repo.update_delivery_status(delivery.delivery_id, DeliveryStatus.SENT)
        assert sent is not None
        assert sent.status == "sent"
        assert sent.attempt_count == 1
        assert sent.sent_at is not None

        # Deactivate subscription
        deactivated = repo.deactivate_subscription(browser_sub.subscription_id)
        assert deactivated is not None
        assert deactivated.is_active is False
        assert len(repo.list_active_subscriptions("JK-KAT-01", HazardType.FLOOD)) == 1

    engine.dispose()
