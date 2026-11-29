"""OTP generation, hashing, cooldown, and verification service for SMS subscriptions."""

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from app.config import get_settings
from app.repositories.notification_repository import NotificationRepository
from app.schemas.notification import NotificationChannel, NotificationSubscriptionResponse
from app.services.sms_service import SMSService


class OTPSubscriptionNotFoundError(LookupError):
    """Raised when the target SMS subscription does not exist."""


class OTPCooldownError(ValueError):
    """Raised when an OTP resend is requested before cooldown elapses."""


class OTPVerificationError(ValueError):
    """Raised when an OTP is missing, expired, exhausted, or incorrect."""


class OTPDeliveryError(RuntimeError):
    """Raised when the SMS provider fails to deliver the OTP."""


class OTPService:
    """Generates and verifies 6-digit hashed OTPs with expiry, cooldown, and attempt limits."""

    def __init__(
        self,
        repo: NotificationRepository,
        sms_service: SMSService | None = None,
    ) -> None:
        self._repo = repo
        self._sms = sms_service or SMSService()

    @staticmethod
    def _ensure_utc(dt: datetime) -> datetime:
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)

    @staticmethod
    def _hash_otp(subscription_id: str, otp_code: str) -> str:
        secret = get_settings().jwt_secret_key.encode("utf-8")
        msg = f"{subscription_id}:{otp_code}".encode("utf-8")
        return hmac.new(secret, msg, hashlib.sha256).hexdigest()

    def send_otp(self, subscription_id: str) -> tuple[int, int]:
        """Generate a 6-digit hashed OTP and dispatch it via SMS.

        Returns `(expires_in_seconds, cooldown_seconds)`. Never logs the OTP code.
        """
        sub = self._repo.get_subscription(subscription_id)
        if sub is None or sub.channel != NotificationChannel.SMS.value or not sub.phone_number:
            raise OTPSubscriptionNotFoundError(
                f"SMS subscription '{subscription_id}' not found."
            )

        settings = get_settings()
        now = datetime.now(UTC)
        latest = self._repo.get_latest_otp(subscription_id)
        if latest is not None and latest.consumed_at is None:
            elapsed = (now - self._ensure_utc(latest.created_at)).total_seconds()
            if elapsed < settings.otp_resend_cooldown_seconds:
                remaining = int(settings.otp_resend_cooldown_seconds - elapsed)
                raise OTPCooldownError(
                    f"Please wait {max(1, remaining)}s before requesting another OTP."
                )

        otp_code = f"{secrets.randbelow(1_000_000):06d}"
        otp_hash = self._hash_otp(subscription_id, otp_code)
        expires_at = now + timedelta(minutes=settings.otp_expiry_minutes)
        self._repo.create_otp(
            subscription_id=subscription_id,
            otp_hash=otp_hash,
            expires_at=expires_at,
            max_attempts=settings.otp_max_attempts,
        )

        result = self._sms.send_otp(sub.phone_number, otp_code)
        if not result.success:
            raise OTPDeliveryError(result.error_message or "Failed to send OTP.")

        return (
            settings.otp_expiry_minutes * 60,
            settings.otp_resend_cooldown_seconds,
        )

    def verify_otp(
        self, subscription_id: str, otp_code: str
    ) -> NotificationSubscriptionResponse:
        """Verify a 6-digit OTP and activate the SMS subscription on success."""
        sub = self._repo.get_subscription(subscription_id)
        if sub is None or sub.channel != NotificationChannel.SMS.value:
            raise OTPSubscriptionNotFoundError(
                f"SMS subscription '{subscription_id}' not found."
            )

        otp_row = self._repo.get_latest_otp(subscription_id)
        if otp_row is None or otp_row.consumed_at is not None:
            raise OTPVerificationError("No active verification code found. Request a new OTP.")

        now = datetime.now(UTC)
        if now > self._ensure_utc(otp_row.expires_at):
            raise OTPVerificationError("Verification code has expired. Request a new OTP.")

        if otp_row.attempt_count >= otp_row.max_attempts:
            raise OTPVerificationError(
                "Maximum verification attempts exceeded. Request a new OTP."
            )

        expected_hash = self._hash_otp(subscription_id, otp_code)
        if not hmac.compare_digest(expected_hash, otp_row.otp_hash):
            self._repo.increment_otp_attempts(otp_row.otp_id)
            raise OTPVerificationError("Invalid verification code.")

        self._repo.mark_otp_consumed(otp_row.otp_id)
        verified_sub = self._repo.mark_phone_verified(subscription_id)
        assert verified_sub is not None
        return NotificationSubscriptionResponse(
            subscription_id=verified_sub.subscription_id,
            channel=NotificationChannel(verified_sub.channel),
            location_id=verified_sub.location_id,
            hazard_types=list(verified_sub.hazard_types),
            consent_given=bool(verified_sub.consent_given),
            consent_at=(
                self._ensure_utc(verified_sub.consent_at)
                if verified_sub.consent_at
                else None
            ),
            is_active=bool(verified_sub.is_active),
            phone_verified=verified_sub.phone_verified_at is not None,
            created_at=self._ensure_utc(verified_sub.created_at),
            updated_at=self._ensure_utc(verified_sub.updated_at),
        )
