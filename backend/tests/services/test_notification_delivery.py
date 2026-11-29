"""Tests for OTP verification, location/hazard matching, push/SMS delivery, and retries."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from alembic import command
from alembic.config import Config
from pywebpush import WebPushException

from app.db.session import create_db_engine, get_session_factory
from app.models import AlertActionModel, LocationModel
from app.repositories.alert_repository import AlertRepository
from app.repositories.notification_repository import NotificationRepository
from app.schemas.alert import AlertActionRecord, AlertStatus
from app.schemas.common import HazardType
from app.schemas.notification import (
    BrowserNotificationSubscribeRequest,
    DeliveryStatus,
    NotificationChannel,
    SMSNotificationSubscribeRequest,
)
from app.services.notification_service import NotificationService
from app.services.otp_service import OTPCooldownError, OTPService, OTPVerificationError
from app.services.push_service import PushDispatchResult, PushService
from app.services.sms_service import MockSMSProvider, SMSDispatchResult, SMSService

BACKEND_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture()
def notif_db(tmp_path: Path):
    db_url = f"sqlite:///{tmp_path / 'test_notif_delivery.db'}"
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    engine = create_db_engine(db_url)
    factory = get_session_factory(engine)
    session = factory()
    session.add_all(
        [
            LocationModel(
                location_id="JK-KAT-01",
                name="Katra — Trikuta Foothills",
                admin_unit="Reasi District, J&K",
                latitude=32.9916,
                longitude=74.9318,
                geom={"type": "Point", "coordinates": [74.9318, 32.9916]},
                supported_hazards=["flood", "avalanche"],
                coverage_status="supported",
                coverage_note="Test A",
                is_demo_fixture=True,
                provenance="test",
            ),
            LocationModel(
                location_id="JK-GUL-01",
                name="Gulmarg — Affarwat Ridge",
                admin_unit="Baramulla District, J&K",
                latitude=34.0484,
                longitude=74.3805,
                geom={"type": "Point", "coordinates": [74.3805, 34.0484]},
                supported_hazards=["avalanche"],
                coverage_status="supported",
                coverage_note="Test B",
                is_demo_fixture=True,
                provenance="test",
            ),
        ]
    )
    session.commit()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_otp_generation_expiry_attempts_cooldown_and_verification(notif_db) -> None:
    repo = NotificationRepository(notif_db)
    sms_provider = MockSMSProvider()
    otp_service = OTPService(repo, sms_service=SMSService(sms_provider))

    sub = repo.create_subscription(
        SMSNotificationSubscribeRequest(
            location_id="JK-KAT-01",
            hazard_types=[HazardType.FLOOD],
            phone_number="+919876543210",
            consent_given=True,
        ),
        NotificationChannel.SMS,
    )
    assert sub.is_active is False

    expires_in, cooldown = otp_service.send_otp(sub.subscription_id)
    assert expires_in == 300
    assert cooldown == 60
    assert len(sms_provider.sent_messages) == 1
    sent_text = sms_provider.sent_messages[0][1]
    # Extract 6-digit OTP from mock SMS
    otp_code = next(tok.rstrip(".") for tok in sent_text.split() if tok.rstrip(".").isdigit())

    # Cooldown prevents immediate resend
    with pytest.raises(OTPCooldownError):
        otp_service.send_otp(sub.subscription_id)

    # Wrong OTP fails and increments attempt count
    with pytest.raises(OTPVerificationError, match="Invalid"):
        otp_service.verify_otp(sub.subscription_id, "000000")

    # Correct OTP verifies and activates subscription
    verified = otp_service.verify_otp(sub.subscription_id, otp_code)
    assert verified.is_active is True
    assert verified.phone_verified is True

    # Reusing consumed OTP fails
    with pytest.raises(OTPVerificationError):
        otp_service.verify_otp(sub.subscription_id, otp_code)


def test_otp_expired_and_max_attempts_rejected(notif_db) -> None:
    repo = NotificationRepository(notif_db)
    otp_service = OTPService(repo, sms_service=SMSService(MockSMSProvider()))
    sub = repo.create_subscription(
        SMSNotificationSubscribeRequest(
            location_id="JK-KAT-01",
            hazard_types=[HazardType.FLOOD],
            phone_number="+919876543211",
            consent_given=True,
        ),
        NotificationChannel.SMS,
    )
    # Expired OTP
    repo.create_otp(
        subscription_id=sub.subscription_id,
        otp_hash=otp_service._hash_otp(sub.subscription_id, "123456"),
        expires_at=datetime.now(UTC) - timedelta(minutes=1),
        max_attempts=5,
    )
    with pytest.raises(OTPVerificationError, match="expired"):
        otp_service.verify_otp(sub.subscription_id, "123456")

    # Exhausted attempts
    row = repo.create_otp(
        subscription_id=sub.subscription_id,
        otp_hash=otp_service._hash_otp(sub.subscription_id, "654321"),
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
        max_attempts=1,
    )
    repo.increment_otp_attempts(row.otp_id)
    with pytest.raises(OTPVerificationError, match="Maximum"):
        otp_service.verify_otp(sub.subscription_id, "654321")


def test_location_hazard_filtering_dedup_escalation_and_expiry(
    notif_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = NotificationRepository(notif_db)

    # 1. Katra browser flood+avalanche (active)
    sub_katra_browser = repo.create_subscription(
        BrowserNotificationSubscribeRequest(
            location_id="JK-KAT-01",
            hazard_types=[HazardType.FLOOD, HazardType.AVALANCHE],
            consent_given=True,
            push_subscription={
                "endpoint": "https://push.example/katra-1",
                "p256dh": "k1",
                "auth": "a1",
            },
        ),
        NotificationChannel.BROWSER,
    )
    # 2. Katra verified SMS flood-only
    sub_katra_sms_verified = repo.create_subscription(
        SMSNotificationSubscribeRequest(
            location_id="JK-KAT-01",
            hazard_types=[HazardType.FLOOD],
            phone_number="+919876543210",
            consent_given=True,
        ),
        NotificationChannel.SMS,
    )
    repo.mark_phone_verified(sub_katra_sms_verified.subscription_id)

    # 3. Katra unverified SMS flood-only (must NOT receive)
    repo.create_subscription(
        SMSNotificationSubscribeRequest(
            location_id="JK-KAT-01",
            hazard_types=[HazardType.FLOOD],
            phone_number="+919876540000",
            consent_given=True,
        ),
        NotificationChannel.SMS,
    )
    # 4. Katra avalanche-only browser (must NOT receive flood alert)
    repo.create_subscription(
        BrowserNotificationSubscribeRequest(
            location_id="JK-KAT-01",
            hazard_types=[HazardType.AVALANCHE],
            consent_given=True,
            push_subscription={
                "endpoint": "https://push.example/katra-aval",
                "p256dh": "k2",
                "auth": "a2",
            },
        ),
        NotificationChannel.BROWSER,
    )
    # 5. Gulmarg flood browser (wrong location, must NOT receive)
    repo.create_subscription(
        BrowserNotificationSubscribeRequest(
            location_id="JK-GUL-01",
            hazard_types=[HazardType.FLOOD],
            consent_given=True,
            push_subscription={
                "endpoint": "https://push.example/gulmarg",
                "p256dh": "k3",
                "auth": "a3",
            },
        ),
        NotificationChannel.BROWSER,
    )

    now = datetime.now(UTC)
    alert = AlertRepository(notif_db).create(
        AlertActionRecord(
            alert_id="alert-flood-katra-01",
            location_id="JK-KAT-01",
            hazard_type=HazardType.FLOOD,
            risk_id=None,
            priority_level="HIGH",
            priority_score=0.84,
            title="HIGH Flood Alert — JK-KAT-01",
            recommendation="Monitor river levels",
            explanation=["Heavy rainfall"],
            status=AlertStatus.ACTIVE,
            is_official_warning=False,
            created_at=now,
        )
    )

    push_calls: list[str] = []
    push_service = PushService()

    def _mock_send_push(sub, payload):  # type: ignore[no-untyped-def]
        push_calls.append(sub.subscription_id)
        assert "AI-generated" in payload["body"]
        return PushDispatchResult(success=True)

    monkeypatch.setattr(push_service, "send_push", _mock_send_push)
    sms_provider = MockSMSProvider()
    notif_service = NotificationService(
        repo, push_service=push_service, sms_service=SMSService(sms_provider)
    )

    # First dispatch: only katra browser flood+avalanche & katra verified SMS flood
    deliveries = notif_service.notify_for_alert(
        alert, event_key="alert:HIGH", location_name="Katra"
    )
    assert len(deliveries) == 2
    assert push_calls == [sub_katra_browser.subscription_id]
    assert len(sms_provider.sent_messages) == 1
    assert sms_provider.sent_messages[0][0] == "+919876543210"
    assert "AI-generated risk notification" in sms_provider.sent_messages[0][1]

    # Duplicate dispatch for same event_key -> 0 new deliveries
    dup_deliveries = notif_service.notify_for_alert(
        alert, event_key="alert:HIGH", location_name="Katra"
    )
    assert dup_deliveries == []

    # Escalation to CRITICAL (new event_key) -> sends new deliveries
    escalated_alert = alert.model_copy(update={"priority_level": "CRITICAL"})
    esc_deliveries = notif_service.notify_for_alert(
        escalated_alert, event_key="alert:CRITICAL", location_name="Katra"
    )
    assert len(esc_deliveries) == 2

    # Expired browser endpoint (410) deactivates subscription
    monkeypatch.setattr(
        "app.services.push_service.webpush",
        lambda **kwargs: (_ for _ in ()).throw(
            WebPushException("Gone", response=SimpleNamespace(status_code=410))
        ),
    )
    monkeypatch.setattr(
        "app.services.push_service.get_settings",
        lambda: SimpleNamespace(
            vapid_private_key="priv", vapid_claims_email="mailto:test@example.com"
        ),
    )
    real_push = PushService()
    exp_service = NotificationService(
        repo, push_service=real_push, sms_service=SMSService(sms_provider)
    )
    exp_deliveries = exp_service.notify_for_alert(
        escalated_alert, event_key="alert:TEST_EXPIRED", location_name="Katra"
    )
    browser_exp = next(d for d in exp_deliveries if d.channel == NotificationChannel.BROWSER.value)
    assert browser_exp.status == DeliveryStatus.EXPIRED.value
    refreshed_sub = repo.get_subscription(sub_katra_browser.subscription_id)
    assert refreshed_sub is not None and refreshed_sub.is_active is False


def test_transient_sms_failure_retries_up_to_limit(notif_db) -> None:
    repo = NotificationRepository(notif_db)
    sub = repo.create_subscription(
        SMSNotificationSubscribeRequest(
            location_id="JK-KAT-01",
            hazard_types=[HazardType.FLOOD],
            phone_number="+919876549999",
            consent_given=True,
        ),
        NotificationChannel.SMS,
    )
    repo.mark_phone_verified(sub.subscription_id)

    class _FailingSMSProvider:
        def __init__(self) -> None:
            self.calls = 0

        def send(self, phone_number: str, message: str) -> SMSDispatchResult:
            self.calls += 1
            return SMSDispatchResult(success=False, error_message="Gateway timeout")

    failing_provider = _FailingSMSProvider()
    alert = AlertRepository(notif_db).create(
        AlertActionRecord(
            alert_id="alert-flood-fail-1",
            location_id="JK-KAT-01",
            hazard_type=HazardType.FLOOD,
            risk_id=None,
            priority_level="HIGH",
            priority_score=0.81,
            title="HIGH Flood Alert — JK-KAT-01",
            recommendation="Monitor river levels",
            explanation=["Heavy rainfall"],
            status=AlertStatus.ACTIVE,
            is_official_warning=False,
            created_at=datetime.now(UTC),
        )
    )
    svc = NotificationService(repo, sms_service=SMSService(failing_provider))
    deliveries = svc.notify_for_alert(alert, event_key="alert:HIGH")
    assert len(deliveries) == 1
    assert failing_provider.calls == NotificationService.MAX_DELIVERY_ATTEMPTS
    assert deliveries[0].status == DeliveryStatus.FAILED.value
    assert deliveries[0].attempt_count == NotificationService.MAX_DELIVERY_ATTEMPTS
    assert deliveries[0].error_message == "Gateway timeout"
