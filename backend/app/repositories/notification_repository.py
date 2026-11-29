"""Repository for notification subscriptions, OTP verification, and delivery records."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.notification import (
    NotificationDeliveryModel,
    NotificationOTPModel,
    NotificationSubscriptionModel,
)
from app.schemas.common import HazardType
from app.schemas.notification import (
    BrowserNotificationSubscribeRequest,
    DeliveryStatus,
    NotificationChannel,
    SMSNotificationSubscribeRequest,
)


class NotificationRepository:
    """Handles database operations for subscriptions, OTPs, and deliveries."""

    def __init__(self, db: Session) -> None:
        self.db = db

    @staticmethod
    def _ensure_utc(dt: datetime | None) -> datetime | None:
        if dt is None:
            return None
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)

    def create_subscription(
        self,
        data: BrowserNotificationSubscribeRequest | SMSNotificationSubscribeRequest,
        channel: NotificationChannel,
    ) -> NotificationSubscriptionModel:
        """Save a browser or SMS subscription."""
        now = datetime.now(UTC)
        model = NotificationSubscriptionModel(
            subscription_id=uuid4().hex,
            channel=channel.value,
            location_id=data.location_id,
            hazard_types=[hazard.value for hazard in data.hazard_types],
            consent_given=data.consent_given,
            consent_at=now,
            # SMS remains inactive until phone verification is completed.
            is_active=(channel == NotificationChannel.BROWSER),
            created_at=now,
            updated_at=now,
        )
        if isinstance(data, BrowserNotificationSubscribeRequest):
            model.push_endpoint = str(data.push_subscription.endpoint)
            model.push_p256dh = data.push_subscription.p256dh
            model.push_auth = data.push_subscription.auth
        else:
            model.phone_number = data.phone_number

        self.db.add(model)
        self.db.commit()
        self.db.refresh(model)
        return model

    def get_subscription(
        self, subscription_id: str
    ) -> NotificationSubscriptionModel | None:
        """Find a subscriber by ID."""
        return self.db.get(NotificationSubscriptionModel, subscription_id)

    def list_active_subscriptions(
        self,
        location_id: str,
        hazard_type: HazardType | None = None,
        channel: NotificationChannel | None = None,
    ) -> list[NotificationSubscriptionModel]:
        """Find active subscribers for a location, optionally filtered by hazard and channel."""
        stmt = select(NotificationSubscriptionModel).where(
            NotificationSubscriptionModel.location_id == location_id,
            NotificationSubscriptionModel.is_active.is_(True),
        )
        if channel is not None:
            stmt = stmt.where(NotificationSubscriptionModel.channel == channel.value)
        stmt = stmt.order_by(NotificationSubscriptionModel.created_at.asc())
        rows = list(self.db.scalars(stmt).all())
        if hazard_type is not None:
            rows = [r for r in rows if hazard_type.value in (r.hazard_types or [])]
        return rows

    def list_subscriptions(
        self,
        *,
        location_id: str | None = None,
        channel: NotificationChannel | None = None,
        active_only: bool = False,
    ) -> list[NotificationSubscriptionModel]:
        """List subscriptions ordered newest-first for operator inspection."""
        stmt = select(NotificationSubscriptionModel)
        if location_id:
            stmt = stmt.where(NotificationSubscriptionModel.location_id == location_id)
        if channel is not None:
            stmt = stmt.where(NotificationSubscriptionModel.channel == channel.value)
        if active_only:
            stmt = stmt.where(NotificationSubscriptionModel.is_active.is_(True))
        stmt = stmt.order_by(NotificationSubscriptionModel.created_at.desc())
        return list(self.db.scalars(stmt).all())

    def mark_phone_verified(
        self, subscription_id: str
    ) -> NotificationSubscriptionModel | None:
        """Activate an SMS subscription after phone verification."""
        row = self.db.get(NotificationSubscriptionModel, subscription_id)
        if row is None:
            return None
        now = datetime.now(UTC)
        row.phone_verified_at = now
        row.is_active = True
        row.updated_at = now
        self.db.commit()
        self.db.refresh(row)
        return row

    def deactivate_subscription(
        self, subscription_id: str
    ) -> NotificationSubscriptionModel | None:
        """Unsubscribe a subscriber by marking the subscription inactive."""
        row = self.db.get(NotificationSubscriptionModel, subscription_id)
        if row is None:
            return None
        row.is_active = False
        row.updated_at = datetime.now(UTC)
        self.db.commit()
        self.db.refresh(row)
        return row

    def create_otp(
        self,
        *,
        subscription_id: str,
        otp_hash: str,
        expires_at: datetime,
        max_attempts: int = 5,
    ) -> NotificationOTPModel:
        """Persist a hashed OTP record for phone verification."""
        now = datetime.now(UTC)
        model = NotificationOTPModel(
            otp_id=uuid4().hex,
            subscription_id=subscription_id,
            otp_hash=otp_hash,
            expires_at=expires_at,
            attempt_count=0,
            max_attempts=max_attempts,
            created_at=now,
        )
        self.db.add(model)
        self.db.commit()
        self.db.refresh(model)
        return model

    def get_latest_otp(self, subscription_id: str) -> NotificationOTPModel | None:
        """Fetch the most recent OTP record for a subscription."""
        stmt = (
            select(NotificationOTPModel)
            .where(NotificationOTPModel.subscription_id == subscription_id)
            .order_by(NotificationOTPModel.created_at.desc())
            .limit(1)
        )
        return self.db.scalars(stmt).first()

    def increment_otp_attempts(self, otp_id: str) -> NotificationOTPModel | None:
        """Increment verification attempt counter on an OTP record."""
        row = self.db.get(NotificationOTPModel, otp_id)
        if row is None:
            return None
        row.attempt_count += 1
        self.db.commit()
        self.db.refresh(row)
        return row

    def mark_otp_consumed(self, otp_id: str) -> NotificationOTPModel | None:
        """Mark an OTP record as consumed after successful verification."""
        row = self.db.get(NotificationOTPModel, otp_id)
        if row is None:
            return None
        row.consumed_at = datetime.now(UTC)
        self.db.commit()
        self.db.refresh(row)
        return row

    def create_delivery(
        self,
        *,
        subscription_id: str,
        alert_id: str,
        channel: NotificationChannel,
        event_key: str,
    ) -> NotificationDeliveryModel | None:
        """Create a pending delivery record; returns None if already recorded for this event."""
        now = datetime.now(UTC)
        model = NotificationDeliveryModel(
            delivery_id=uuid4().hex,
            subscription_id=subscription_id,
            alert_id=alert_id,
            channel=channel.value,
            event_key=event_key,
            status=DeliveryStatus.PENDING.value,
            attempt_count=0,
            created_at=now,
            updated_at=now,
        )
        self.db.add(model)
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            return None
        self.db.refresh(model)
        return model

    def update_delivery_status(
        self,
        delivery_id: str,
        status: DeliveryStatus,
        *,
        error_message: str | None = None,
        increment_attempt: bool = True,
    ) -> NotificationDeliveryModel | None:
        """Record whether a notification was sent, failed, or expired."""
        row = self.db.get(NotificationDeliveryModel, delivery_id)
        if row is None:
            return None
        now = datetime.now(UTC)
        row.status = status.value
        if increment_attempt:
            row.attempt_count += 1
        if status == DeliveryStatus.SENT:
            row.sent_at = now
            row.error_message = None
        elif error_message is not None:
            row.error_message = error_message
        row.updated_at = now
        self.db.commit()
        self.db.refresh(row)
        return row

    def list_deliveries(
        self,
        *,
        alert_id: str | None = None,
        status: DeliveryStatus | None = None,
        channel: NotificationChannel | None = None,
    ) -> list[NotificationDeliveryModel]:
        """List delivery records ordered newest-first."""
        stmt = select(NotificationDeliveryModel)
        if alert_id:
            stmt = stmt.where(NotificationDeliveryModel.alert_id == alert_id)
        if status is not None:
            stmt = stmt.where(NotificationDeliveryModel.status == status.value)
        if channel is not None:
            stmt = stmt.where(NotificationDeliveryModel.channel == channel.value)
        stmt = stmt.order_by(NotificationDeliveryModel.created_at.desc())
        return list(self.db.scalars(stmt).all())

    def get_delivery_statistics(self) -> dict[str, int]:
        """Return aggregated subscription and delivery counts."""
        active_browser = self.db.scalar(
            select(func.count()).select_from(NotificationSubscriptionModel).where(
                NotificationSubscriptionModel.is_active.is_(True),
                NotificationSubscriptionModel.channel == NotificationChannel.BROWSER.value,
            )
        )
        active_sms = self.db.scalar(
            select(func.count()).select_from(NotificationSubscriptionModel).where(
                NotificationSubscriptionModel.is_active.is_(True),
                NotificationSubscriptionModel.channel == NotificationChannel.SMS.value,
            )
        )
        sent = self.db.scalar(
            select(func.count()).select_from(NotificationDeliveryModel).where(
                NotificationDeliveryModel.status == DeliveryStatus.SENT.value
            )
        )
        failed = self.db.scalar(
            select(func.count()).select_from(NotificationDeliveryModel).where(
                NotificationDeliveryModel.status == DeliveryStatus.FAILED.value
            )
        )
        pending = self.db.scalar(
            select(func.count()).select_from(NotificationDeliveryModel).where(
                NotificationDeliveryModel.status == DeliveryStatus.PENDING.value
            )
        )
        expired = self.db.scalar(
            select(func.count()).select_from(NotificationDeliveryModel).where(
                NotificationDeliveryModel.status == DeliveryStatus.EXPIRED.value
            )
        )
        b = int(active_browser or 0)
        s = int(active_sms or 0)
        sent_n = int(sent or 0)
        failed_n = int(failed or 0)
        pending_n = int(pending or 0)
        expired_n = int(expired or 0)
        return {
            "active_subscriptions": b + s,
            "browser_subscriptions": b,
            "sms_subscriptions": s,
            "total_deliveries": sent_n + failed_n + pending_n + expired_n,
            "sent_count": sent_n,
            "failed_count": failed_n,
            "pending_count": pending_n,
            "expired_count": expired_n,
        }
