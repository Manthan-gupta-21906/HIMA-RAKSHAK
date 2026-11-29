"""Request and response schemas for disaster notifications."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl

from app.schemas.common import AwareDatetime, HazardType


class NotificationChannel(StrEnum):
    """Available notification delivery channels."""

    BROWSER = "browser"
    SMS = "sms"


class DeliveryStatus(StrEnum):
    """Lifecycle status for a notification delivery attempt."""

    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    EXPIRED = "expired"


class PushSubscriptionData(BaseModel):
    """Browser push details received from the browser."""

    endpoint: HttpUrl
    p256dh: str = Field(min_length=1, max_length=255)
    auth: str = Field(min_length=1, max_length=255)


class BrowserNotificationSubscribeRequest(BaseModel):
    """Information required to subscribe to browser notifications."""

    location_id: str = Field(min_length=1, max_length=32)
    hazard_types: list[HazardType] = Field(min_length=1)
    consent_given: Literal[True]
    push_subscription: PushSubscriptionData


class SMSNotificationSubscribeRequest(BaseModel):
    """Information required to subscribe to SMS notifications."""

    location_id: str = Field(min_length=1, max_length=32)
    hazard_types: list[HazardType] = Field(min_length=1)
    phone_number: str = Field(pattern=r"^\+[1-9]\d{7,14}$")
    consent_given: Literal[True]


class NotificationSubscriptionResponse(BaseModel):
    """Public-safe subscription response omitting phone numbers and push keys."""

    subscription_id: str
    channel: NotificationChannel
    location_id: str
    hazard_types: list[HazardType]
    consent_given: bool
    consent_at: AwareDatetime | None = None
    is_active: bool
    phone_verified: bool = False
    created_at: AwareDatetime
    updated_at: AwareDatetime


class NotificationDeliveryRecord(BaseModel):
    """Delivery tracking contract for a single alert notification event."""

    delivery_id: str
    subscription_id: str
    alert_id: str
    channel: NotificationChannel
    event_key: str
    status: DeliveryStatus = DeliveryStatus.PENDING
    attempt_count: int = Field(default=0, ge=0)
    error_message: str | None = None
    sent_at: AwareDatetime | None = None
    created_at: AwareDatetime
    updated_at: AwareDatetime


class NotificationDeliveryListResponse(BaseModel):
    """Response envelope for listing notification deliveries."""

    total: int
    items: list[NotificationDeliveryRecord]


class SendOTPRequest(BaseModel):
    """Request to issue a verification OTP for an SMS subscription."""

    subscription_id: str = Field(min_length=1, max_length=64)


class SendOTPResponse(BaseModel):
    """Response returned after dispatching an OTP (never includes the OTP code)."""

    subscription_id: str
    expires_in_seconds: int
    cooldown_seconds: int
    message: str


class VerifyOTPRequest(BaseModel):
    """Request to verify a six-digit SMS OTP."""

    subscription_id: str = Field(min_length=1, max_length=64)
    otp_code: str = Field(pattern=r"^\d{6}$")


class PublicNotificationStatusResponse(BaseModel):
    """Aggregated public notification status without any personal data."""

    active_browser_subscriptions: int
    active_sms_subscriptions: int
    total_sent: int
    total_failed: int
    total_pending: int
    total_expired: int


class NotificationStatisticsResponse(BaseModel):
    """Operator/admin delivery statistics across channels and statuses."""

    active_subscriptions: int
    browser_subscriptions: int
    sms_subscriptions: int
    total_deliveries: int
    sent_count: int
    failed_count: int
    pending_count: int
    expired_count: int


class OperatorSubscriptionSummary(BaseModel):
    """Operator-facing subscription summary with masked phone number."""

    subscription_id: str
    channel: NotificationChannel
    location_id: str
    hazard_types: list[HazardType]
    masked_phone: str | None = None
    phone_verified: bool
    consent_given: bool
    is_active: bool
    created_at: AwareDatetime


class OperatorSubscriptionListResponse(BaseModel):
    """Response envelope for operator subscription inspection."""

    total: int
    items: list[OperatorSubscriptionSummary]
