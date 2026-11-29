"""Public subscription/OTP routes and operator notification delivery endpoints."""

from collections import defaultdict, deque
from collections.abc import Generator
from datetime import UTC, datetime
import time

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.auth import require_operator
from app.config import get_settings
from app.db.session import get_db
from app.models.notification import NotificationDeliveryModel, NotificationSubscriptionModel
from app.repositories.location_repository import SqlAlchemyLocationRepository
from app.repositories.notification_repository import NotificationRepository
from app.schemas.auth import CurrentUser
from app.schemas.common import HazardType
from app.schemas.notification import (
    BrowserNotificationSubscribeRequest,
    DeliveryStatus,
    NotificationChannel,
    NotificationDeliveryListResponse,
    NotificationDeliveryRecord,
    NotificationStatisticsResponse,
    NotificationSubscriptionResponse,
    OperatorSubscriptionListResponse,
    OperatorSubscriptionSummary,
    PublicNotificationStatusResponse,
    SendOTPRequest,
    SendOTPResponse,
    SMSNotificationSubscribeRequest,
    VerifyOTPRequest,
)
from app.services.otp_service import (
    OTPCooldownError,
    OTPDeliveryError,
    OTPService,
    OTPSubscriptionNotFoundError,
    OTPVerificationError,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])

_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)


def _enforce_rate_limit(
    request: Request,
    bucket: str,
    *,
    max_requests: int = 30,
    window_seconds: int = 60,
) -> None:
    """Apply a lightweight per-IP sliding-window rate limit outside test mode."""
    if get_settings().app_env.lower() == "test":
        return
    client_host = request.client.host if request.client else "unknown"
    key = f"{bucket}:{client_host}"
    now = time.monotonic()
    q = _RATE_BUCKETS[key]
    while q and (now - q[0]) > window_seconds:
        q.popleft()
    if len(q) >= max_requests:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please try again later.",
        )
    q.append(now)


def _get_db() -> Generator[Session, None, None]:
    """Provide a database session."""
    yield from get_db()


def get_notification_repository(
    db: Session = Depends(_get_db),
) -> NotificationRepository:
    """Create the notification repository."""
    return NotificationRepository(db)


def get_otp_service(
    repo: NotificationRepository = Depends(get_notification_repository),
) -> OTPService:
    """Create the OTP verification service."""
    return OTPService(repo)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _mask_phone(phone: str | None) -> str | None:
    if not phone:
        return None
    if len(phone) <= 4:
        return "*" * len(phone)
    return f"{phone[:3]}{'*' * max(2, len(phone) - 7)}{phone[-4:]}"


def _to_response(
    model: NotificationSubscriptionModel,
) -> NotificationSubscriptionResponse:
    """Convert a database subscription into a safe API response."""
    return NotificationSubscriptionResponse(
        subscription_id=model.subscription_id,
        channel=NotificationChannel(model.channel),
        location_id=model.location_id,
        hazard_types=[HazardType(h) for h in (model.hazard_types or [])],
        consent_given=bool(model.consent_given),
        consent_at=_ensure_utc(model.consent_at),
        is_active=bool(model.is_active),
        phone_verified=model.phone_verified_at is not None,
        created_at=_ensure_utc(model.created_at) or datetime.now(UTC),
        updated_at=_ensure_utc(model.updated_at) or datetime.now(UTC),
    )


def _to_delivery_record(row: NotificationDeliveryModel) -> NotificationDeliveryRecord:
    return NotificationDeliveryRecord(
        delivery_id=row.delivery_id,
        subscription_id=row.subscription_id,
        alert_id=row.alert_id,
        channel=NotificationChannel(row.channel),
        event_key=row.event_key,
        status=DeliveryStatus(row.status),
        attempt_count=int(row.attempt_count or 0),
        error_message=row.error_message,
        sent_at=_ensure_utc(row.sent_at),
        created_at=_ensure_utc(row.created_at) or datetime.now(UTC),
        updated_at=_ensure_utc(row.updated_at) or datetime.now(UTC),
    )


@router.get(
    "/push/public-key",
    summary="Get the public VAPID key for browser notifications",
)
def get_push_public_key() -> dict[str, str]:
    """Return the public VAPID key. Never expose the private key."""
    public_key = get_settings().vapid_public_key
    if not public_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Browser notifications are not configured.",
        )
    return {"public_key": public_key}


@router.get(
    "/locations",
    summary="List locations available for public notification subscriptions",
)
def get_notification_locations(
    db: Session = Depends(_get_db),
) -> list[dict[str, str]]:
    """Return location IDs and names for public notification preferences."""
    locations = SqlAlchemyLocationRepository(db).list_all()
    return [
        {
            "location_id": location.location_id,
            "name": location.name,
            "admin_unit": location.admin_unit,
        }
        for location in locations
    ]


@router.get(
    "/public-status",
    response_model=PublicNotificationStatusResponse,
    summary="Aggregated public notification status (no personal data)",
)
def get_public_notification_status(
    repo: NotificationRepository = Depends(get_notification_repository),
) -> PublicNotificationStatusResponse:
    """Return aggregate subscription and delivery counts without exposing PII."""
    stats = repo.get_delivery_statistics()
    return PublicNotificationStatusResponse(
        active_browser_subscriptions=stats["browser_subscriptions"],
        active_sms_subscriptions=stats["sms_subscriptions"],
        total_sent=stats["sent_count"],
        total_failed=stats["failed_count"],
        total_pending=stats["pending_count"],
        total_expired=stats["expired_count"],
    )


@router.get(
    "/deliveries",
    response_model=NotificationDeliveryListResponse,
    summary="List notification delivery records (operator/admin only)",
)
def list_deliveries(
    alert_id: str | None = Query(default=None),
    delivery_status: DeliveryStatus | None = Query(default=None, alias="status"),
    channel: NotificationChannel | None = Query(default=None),
    _user: CurrentUser = Depends(require_operator),
    repo: NotificationRepository = Depends(get_notification_repository),
) -> NotificationDeliveryListResponse:
    """Inspect notification delivery history and failures (operators/admins only)."""
    rows = repo.list_deliveries(alert_id=alert_id, status=delivery_status, channel=channel)
    items = [_to_delivery_record(r) for r in rows]
    return NotificationDeliveryListResponse(total=len(items), items=items)


@router.get(
    "/statistics",
    response_model=NotificationStatisticsResponse,
    summary="Get notification delivery statistics (operator/admin only)",
)
def get_notification_statistics(
    _user: CurrentUser = Depends(require_operator),
    repo: NotificationRepository = Depends(get_notification_repository),
) -> NotificationStatisticsResponse:
    """Return detailed delivery and subscription metrics for operators/admins."""
    return NotificationStatisticsResponse(**repo.get_delivery_statistics())


@router.get(
    "/subscriptions",
    response_model=OperatorSubscriptionListResponse,
    summary="List subscriptions with masked contact info (operator/admin only)",
)
def list_operator_subscriptions(
    location_id: str | None = Query(default=None),
    channel: NotificationChannel | None = Query(default=None),
    active_only: bool = Query(default=False),
    _user: CurrentUser = Depends(require_operator),
    repo: NotificationRepository = Depends(get_notification_repository),
) -> OperatorSubscriptionListResponse:
    """List subscriptions for operator oversight without exposing raw phone numbers/keys."""
    rows = repo.list_subscriptions(
        location_id=location_id,
        channel=channel,
        active_only=active_only,
    )
    items = [
        OperatorSubscriptionSummary(
            subscription_id=r.subscription_id,
            channel=NotificationChannel(r.channel),
            location_id=r.location_id,
            hazard_types=[HazardType(h) for h in (r.hazard_types or [])],
            masked_phone=_mask_phone(r.phone_number),
            phone_verified=r.phone_verified_at is not None,
            consent_given=bool(r.consent_given),
            is_active=bool(r.is_active),
            created_at=_ensure_utc(r.created_at) or datetime.now(UTC),
        )
        for r in rows
    ]
    return OperatorSubscriptionListResponse(total=len(items), items=items)


def _ensure_location_exists(db: Session, location_id: str) -> None:
    if SqlAlchemyLocationRepository(db).get_by_id(location_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Location not found: {location_id}",
        )


@router.post(
    "/push/subscribe",
    response_model=NotificationSubscriptionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Subscribe a browser to disaster alerts",
)
def subscribe_browser_notifications(
    payload: BrowserNotificationSubscribeRequest,
    request: Request,
    db: Session = Depends(_get_db),
    repo: NotificationRepository = Depends(get_notification_repository),
) -> NotificationSubscriptionResponse:
    """Register a browser push subscription for selected hazards at a location."""
    _enforce_rate_limit(request, "push_subscribe")
    _ensure_location_exists(db, payload.location_id)
    model = repo.create_subscription(payload, NotificationChannel.BROWSER)
    return _to_response(model)


@router.post(
    "/sms/subscribe",
    response_model=NotificationSubscriptionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Subscribe a phone number to SMS disaster alerts",
)
def subscribe_sms_notifications(
    payload: SMSNotificationSubscribeRequest,
    request: Request,
    db: Session = Depends(_get_db),
    repo: NotificationRepository = Depends(get_notification_repository),
) -> NotificationSubscriptionResponse:
    """Register an SMS subscription (inactive until phone verification is completed)."""
    _enforce_rate_limit(request, "sms_subscribe")
    _ensure_location_exists(db, payload.location_id)
    model = repo.create_subscription(payload, NotificationChannel.SMS)
    return _to_response(model)


@router.post(
    "/sms/send-otp",
    response_model=SendOTPResponse,
    summary="Send a 6-digit verification OTP for an SMS subscription",
)
def send_sms_otp(
    payload: SendOTPRequest,
    request: Request,
    otp_service: OTPService = Depends(get_otp_service),
) -> SendOTPResponse:
    """Issue and dispatch a 6-digit OTP to verify an SMS subscription."""
    _enforce_rate_limit(request, "sms_send_otp", max_requests=10, window_seconds=60)
    try:
        expires_in, cooldown = otp_service.send_otp(payload.subscription_id)
    except OTPSubscriptionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except OTPCooldownError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)
        ) from exc
    except OTPDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)
        ) from exc
    return SendOTPResponse(
        subscription_id=payload.subscription_id,
        expires_in_seconds=expires_in,
        cooldown_seconds=cooldown,
        message="Verification code sent via SMS.",
    )


@router.post(
    "/sms/verify-otp",
    response_model=NotificationSubscriptionResponse,
    summary="Verify a 6-digit OTP and activate an SMS subscription",
)
def verify_sms_otp(
    payload: VerifyOTPRequest,
    request: Request,
    otp_service: OTPService = Depends(get_otp_service),
) -> NotificationSubscriptionResponse:
    """Verify the 6-digit OTP and activate the SMS subscription."""
    _enforce_rate_limit(request, "sms_verify_otp", max_requests=20, window_seconds=60)
    try:
        return otp_service.verify_otp(payload.subscription_id, payload.otp_code)
    except OTPSubscriptionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except OTPVerificationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.delete(
    "/{subscription_id}",
    response_model=NotificationSubscriptionResponse,
    summary="Unsubscribe from disaster alerts",
)
def unsubscribe_notifications(
    subscription_id: str,
    repo: NotificationRepository = Depends(get_notification_repository),
) -> NotificationSubscriptionResponse:
    """Deactivate an existing browser or SMS notification subscription."""
    model = repo.deactivate_subscription(subscription_id)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Subscription not found: {subscription_id}",
        )
    return _to_response(model)
