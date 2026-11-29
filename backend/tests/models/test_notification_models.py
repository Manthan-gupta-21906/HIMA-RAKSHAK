"""Tests for NotificationSubscriptionModel, NotificationDeliveryModel, and migration."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.db.session import create_db_engine, get_session_factory
from app.models import (
    AlertActionModel,
    LocationModel,
    NotificationDeliveryModel,
    NotificationSubscriptionModel,
)
from app.schemas.notification import (
    BrowserNotificationSubscribeRequest,
    NotificationChannel,
    NotificationSubscriptionResponse,
    SMSNotificationSubscribeRequest,
)

BACKEND_DIR = Path(__file__).resolve().parents[2]


def test_notification_tables_migrate_and_enforce_unique_delivery(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'notifications.db'}"
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    engine = create_db_engine(db_url)
    tables = set(inspect(engine).get_table_names())
    assert {"notification_subscriptions", "notification_deliveries"}.issubset(tables)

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
        db.add_all(
            [
                NotificationSubscriptionModel(
                    subscription_id="sub-browser-katra",
                    channel="browser",
                    location_id="JK-KAT-01",
                    hazard_types=["flood", "avalanche"],
                    push_endpoint="https://push.example/sub/1",
                    consent_given=True,
                    created_at=now,
                    updated_at=now,
                ),
                NotificationSubscriptionModel(
                    subscription_id="sub-sms-katra",
                    channel="sms",
                    location_id="JK-KAT-01",
                    hazard_types=["flood"],
                    phone_number="+919999999999",
                    phone_verified_at=now,
                    consent_given=True,
                    created_at=now,
                    updated_at=now,
                ),
            ]
        )
        db.flush()

        db.add(
            NotificationDeliveryModel(
                delivery_id="deliv-1",
                subscription_id="sub-browser-katra",
                alert_id="alert-flood-katra-1",
                channel="browser",
                event_key="created:HIGH",
                status="sent",
                attempt_count=1,
                sent_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        db.commit()

        # Duplicate (subscription_id, alert_id, channel, event_key) must fail
        db.add(
            NotificationDeliveryModel(
                delivery_id="deliv-dup",
                subscription_id="sub-browser-katra",
                alert_id="alert-flood-katra-1",
                channel="browser",
                event_key="created:HIGH",
                status="pending",
                attempt_count=0,
                created_at=now,
                updated_at=now,
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # Later severity update with distinct event_key succeeds
        db.add(
            NotificationDeliveryModel(
                delivery_id="deliv-2",
                subscription_id="sub-browser-katra",
                alert_id="alert-flood-katra-1",
                channel="browser",
                event_key="escalated:CRITICAL",
                status="pending",
                attempt_count=0,
                created_at=now,
                updated_at=now,
            )
        )
        db.commit()

    engine.dispose()


def test_notification_schemas_validate_consent_phone_and_redact_secrets() -> None:
    browser_req = BrowserNotificationSubscribeRequest(
        location_id="JK-KAT-01",
        hazard_types=["flood", "avalanche"],
        consent_given=True,
        push_subscription={
            "endpoint": "https://push.example/sub/1",
            "p256dh": "key-p256dh",
            "auth": "key-auth",
        },
    )
    assert browser_req.consent_given is True

    sms_req = SMSNotificationSubscribeRequest(
        location_id="JK-KAT-01",
        hazard_types=["flood"],
        phone_number="+919876543210",
        consent_given=True,
    )
    assert sms_req.phone_number == "+919876543210"

    with pytest.raises(ValidationError):
        SMSNotificationSubscribeRequest(
            location_id="JK-KAT-01",
            hazard_types=["flood"],
            phone_number="9876543210",  # missing + country code
            consent_given=True,
        )

    with pytest.raises(ValidationError):
        BrowserNotificationSubscribeRequest(
            location_id="JK-KAT-01",
            hazard_types=["flood"],
            consent_given=False,  # type: ignore[arg-type]
            push_subscription={
                "endpoint": "https://push.example/sub/1",
                "p256dh": "key-p256dh",
                "auth": "key-auth",
            },
        )

    now = datetime.now(UTC)
    resp = NotificationSubscriptionResponse(
        subscription_id="sub-1",
        channel=NotificationChannel.SMS,
        location_id="JK-KAT-01",
        hazard_types=["flood"],
        consent_given=True,
        consent_at=now,
        is_active=True,
        phone_verified=False,
        created_at=now,
        updated_at=now,
    )
    dumped = resp.model_dump()
    assert "phone_number" not in dumped
    assert "push_endpoint" not in dumped
    assert "push_p256dh" not in dumped
    assert "push_auth" not in dumped
