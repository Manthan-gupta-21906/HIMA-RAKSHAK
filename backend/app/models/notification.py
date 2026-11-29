"""ORM models for notification subscriptions and delivery tracking."""

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class NotificationSubscriptionModel(Base):
    """Stores a person's subscription to location-based disaster alerts."""

    __tablename__ = "notification_subscriptions"

    subscription_id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
    )
    channel: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        index=True,
    )
    location_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("locations.location_id"),
        nullable=False,
        index=True,
    )
    hazard_types: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
    )
    phone_number: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        index=True,
    )
    phone_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    push_endpoint: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    push_p256dh: Mapped[str | None] = mapped_column(
        String(256),
        nullable=True,
    )
    push_auth: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
    )
    consent_given: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )
    consent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        index=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )


class NotificationOTPModel(Base):
    """Stores hashed one-time passcodes for SMS phone verification."""

    __tablename__ = "notification_otps"

    otp_id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
    )
    subscription_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("notification_subscriptions.subscription_id"),
        nullable=False,
        index=True,
    )
    otp_hash: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=5,
    )
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        index=True,
    )


class NotificationDeliveryModel(Base):
    """Stores per-event delivery status for alert notifications."""

    __tablename__ = "notification_deliveries"
    __table_args__ = (
        UniqueConstraint(
            "subscription_id",
            "alert_id",
            "channel",
            "event_key",
            name="uq_notification_delivery_event",
        ),
    )

    delivery_id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
    )
    subscription_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("notification_subscriptions.subscription_id"),
        nullable=False,
        index=True,
    )
    alert_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("alerts.alert_id"),
        nullable=False,
        index=True,
    )
    channel: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        index=True,
    )
    event_key: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
        index=True,
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        index=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )


class NotificationOTPModel(Base):
    """Stores hashed one-time passcodes for SMS phone verification."""

    __tablename__ = "notification_otps"

    otp_id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
    )
    subscription_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("notification_subscriptions.subscription_id"),
        nullable=False,
        index=True,
    )
    otp_hash: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=5,
    )
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        index=True,
    )
