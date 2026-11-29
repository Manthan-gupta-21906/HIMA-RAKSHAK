"""Browser Web Push delivery service using pywebpush and VAPID credentials."""

import json
import logging
from dataclasses import dataclass

from pywebpush import WebPushException, webpush

from app.config import get_settings
from app.models.notification import NotificationSubscriptionModel
from app.schemas.alert import AlertActionRecord

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PushDispatchResult:
    """Outcome of a single browser Web Push attempt."""

    success: bool
    expired: bool = False
    error_message: str | None = None


class PushService:
    """Encrypts and sends Web Push notifications via VAPID."""

    @staticmethod
    def build_alert_payload(
        alert: AlertActionRecord, location_label: str | None = None
    ) -> dict[str, str]:
        """Build a push payload clearly identifying AI-generated assessments."""
        area = location_label or alert.location_id
        hazard = alert.hazard_type.value
        return {
            "title": f"{alert.priority_level} {hazard.upper()} RISK",
            "body": (
                f"{alert.priority_level.title()} {hazard} risk detected in {area}. "
                f"AI-generated assessment — follow official safety instructions."
            ),
            "tag": f"{hazard}-{alert.location_id}",
            "url": "/warnings",
        }

    def send_push(
        self,
        subscription: NotificationSubscriptionModel,
        payload: dict[str, str],
    ) -> PushDispatchResult:
        """Send an encrypted Web Push message to a subscribed browser endpoint."""
        if (
            not subscription.push_endpoint
            or not subscription.push_p256dh
            or not subscription.push_auth
        ):
            return PushDispatchResult(
                success=False,
                expired=True,
                error_message="Incomplete browser push subscription keys.",
            )

        settings = get_settings()
        if not settings.vapid_private_key or not settings.vapid_claims_email:
            return PushDispatchResult(
                success=False,
                error_message="VAPID private key or claims email is not configured.",
            )

        sub_info = {
            "endpoint": subscription.push_endpoint,
            "keys": {
                "p256dh": subscription.push_p256dh,
                "auth": subscription.push_auth,
            },
        }
        try:
            webpush(
                subscription_info=sub_info,
                data=json.dumps(payload),
                vapid_private_key=settings.vapid_private_key,
                vapid_claims={"sub": settings.vapid_claims_email},
            )
            return PushDispatchResult(success=True)
        except WebPushException as exc:
            status_code = exc.response.status_code if exc.response is not None else None
            if status_code in {404, 410}:
                logger.info(
                    "Browser push subscription expired (status=%s, sub=%s)",
                    status_code,
                    subscription.subscription_id,
                )
                return PushDispatchResult(
                    success=False,
                    expired=True,
                    error_message=f"Push subscription expired (HTTP {status_code}).",
                )
            logger.warning(
                "WebPush delivery failed (status=%s, sub=%s)",
                status_code,
                subscription.subscription_id,
            )
            return PushDispatchResult(success=False, error_message=str(exc))
        except Exception as exc:  # pragma: no cover - defensive guard
            logger.warning("Unexpected push error (sub=%s): %s", subscription.subscription_id, exc)
            return PushDispatchResult(success=False, error_message=str(exc))
