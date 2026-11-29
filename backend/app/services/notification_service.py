"""Central notification orchestration service for browser push and SMS alerts."""

import logging

from app.models.notification import NotificationDeliveryModel
from app.repositories.notification_repository import NotificationRepository
from app.schemas.alert import AlertActionRecord
from app.schemas.notification import DeliveryStatus, NotificationChannel
from app.services.push_service import PushService
from app.services.sms_service import SMSService

logger = logging.getLogger(__name__)


class NotificationService:
    """Matches eligible subscribers, prevents duplicates, and handles retries/expiration."""

    MAX_DELIVERY_ATTEMPTS = 3

    def __init__(
        self,
        repo: NotificationRepository,
        push_service: PushService | None = None,
        sms_service: SMSService | None = None,
    ) -> None:
        self._repo = repo
        self._push = push_service or PushService()
        self._sms = sms_service or SMSService()

    def notify_for_alert(
        self,
        alert: AlertActionRecord,
        *,
        event_key: str,
        location_name: str | None = None,
    ) -> list[NotificationDeliveryModel]:
        """Deliver browser push and verified SMS notifications for an alert event."""
        subscribers = self._repo.list_active_subscriptions(
            location_id=alert.location_id,
            hazard_type=alert.hazard_type,
        )
        deliveries: list[NotificationDeliveryModel] = []
        push_payload = self._push.build_alert_payload(alert, location_label=location_name)
        sms_message = self._sms.format_alert_message(
            location_label=location_name or alert.location_id,
            hazard_type=alert.hazard_type,
            priority_level=alert.priority_level,
        )

        for sub in subscribers:
            channel = NotificationChannel(sub.channel)
            if channel == NotificationChannel.SMS:
                if sub.phone_verified_at is None or not sub.phone_number:
                    continue

            delivery = self._repo.create_delivery(
                subscription_id=sub.subscription_id,
                alert_id=alert.alert_id,
                channel=channel,
                event_key=event_key,
            )
            if delivery is None:
                # Already recorded for (subscription_id, alert_id, channel, event_key).
                continue

            if channel == NotificationChannel.BROWSER:
                final_delivery = self._deliver_browser(delivery.delivery_id, sub, push_payload)
            else:
                final_delivery = self._deliver_sms(
                    delivery.delivery_id, sub.phone_number or "", sms_message
                )
            if final_delivery is not None:
                deliveries.append(final_delivery)

        logger.info(
            "Notification dispatch complete (alert=%s, event=%s, deliveries=%d)",
            alert.alert_id,
            event_key,
            len(deliveries),
        )
        return deliveries

    def _deliver_browser(
        self,
        delivery_id: str,
        sub,
        payload: dict[str, str],
    ) -> NotificationDeliveryModel | None:
        last_error: str | None = None
        for _ in range(self.MAX_DELIVERY_ATTEMPTS):
            result = self._push.send_push(sub, payload)
            if result.success:
                return self._repo.update_delivery_status(delivery_id, DeliveryStatus.SENT)
            if result.expired:
                self._repo.deactivate_subscription(sub.subscription_id)
                return self._repo.update_delivery_status(
                    delivery_id,
                    DeliveryStatus.EXPIRED,
                    error_message=result.error_message,
                )
            last_error = result.error_message
            self._repo.update_delivery_status(
                delivery_id,
                DeliveryStatus.FAILED,
                error_message=last_error,
            )
        return self._repo.update_delivery_status(
            delivery_id,
            DeliveryStatus.FAILED,
            error_message=last_error,
            increment_attempt=False,
        )

    def _deliver_sms(
        self,
        delivery_id: str,
        phone_number: str,
        message: str,
    ) -> NotificationDeliveryModel | None:
        last_error: str | None = None
        for _ in range(self.MAX_DELIVERY_ATTEMPTS):
            result = self._sms.send_alert(phone_number, message)
            if result.success:
                return self._repo.update_delivery_status(delivery_id, DeliveryStatus.SENT)
            last_error = result.error_message
            self._repo.update_delivery_status(
                delivery_id,
                DeliveryStatus.FAILED,
                error_message=last_error,
            )
        return self._repo.update_delivery_status(
            delivery_id,
            DeliveryStatus.FAILED,
            error_message=last_error,
            increment_attempt=False,
        )
