"""Pluggable SMS provider abstraction and message formatting."""

import logging
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.config import get_settings
from app.schemas.common import HazardType

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SMSDispatchResult:
    """Outcome of a single SMS provider dispatch attempt."""

    success: bool
    provider_message_id: str | None = None
    error_message: str | None = None


class SMSProvider(Protocol):
    """Protocol implemented by SMS gateway adapters (Mock, MSG91, 2Factor, etc.)."""

    def send(self, phone_number: str, message: str) -> SMSDispatchResult:
        """Send an SMS message to an E.164 phone number."""
        ...


class MockSMSProvider:
    """In-memory mock SMS provider for development and automated testing."""

    def __init__(self) -> None:
        self.sent_messages: list[tuple[str, str]] = []

    def send(self, phone_number: str, message: str) -> SMSDispatchResult:
        self.sent_messages.append((phone_number, message))
        return SMSDispatchResult(success=True, provider_message_id="mock-sms-ok")


class MSG91SMSProvider:
    """MSG91 SMS API adapter (requires DLT-registered template/sender in production)."""

    def __init__(self, api_key: str, sender_id: str) -> None:
        self._api_key = api_key
        self._sender_id = sender_id

    def send(self, phone_number: str, message: str) -> SMSDispatchResult:
        if not self._api_key:
            return SMSDispatchResult(success=False, error_message="SMS API key not configured.")
        try:
            resp = httpx.post(
                "https://control.msg91.com/api/v5/flow/",
                headers={"authkey": self._api_key, "Content-Type": "application/json"},
                json={
                    "sender": self._sender_id,
                    "mobiles": phone_number.lstrip("+"),
                    "message": message,
                },
                timeout=10.0,
            )
            if resp.is_success:
                return SMSDispatchResult(success=True, provider_message_id="msg91-ok")
            return SMSDispatchResult(
                success=False, error_message=f"MSG91 HTTP {resp.status_code}"
            )
        except httpx.HTTPError as exc:
            return SMSDispatchResult(success=False, error_message=str(exc))


class TwoFactorSMSProvider:
    """2Factor SMS API adapter."""

    def __init__(self, api_key: str, sender_id: str) -> None:
        self._api_key = api_key
        self._sender_id = sender_id

    def send(self, phone_number: str, message: str) -> SMSDispatchResult:
        if not self._api_key:
            return SMSDispatchResult(success=False, error_message="SMS API key not configured.")
        try:
            resp = httpx.post(
                f"https://2factor.in/API/V1/{self._api_key}/ADDON_SERVICES/SEND/TSMS",
                data={"From": self._sender_id, "To": phone_number, "Msg": message},
                timeout=10.0,
            )
            if resp.is_success:
                return SMSDispatchResult(success=True, provider_message_id="2factor-ok")
            return SMSDispatchResult(
                success=False, error_message=f"2Factor HTTP {resp.status_code}"
            )
        except httpx.HTTPError as exc:
            return SMSDispatchResult(success=False, error_message=str(exc))


def build_sms_provider() -> SMSProvider:
    """Instantiate the configured SMS provider adapter."""
    settings = get_settings()
    provider = settings.sms_provider.strip().lower()
    if provider == "msg91":
        return MSG91SMSProvider(settings.sms_api_key, settings.sms_sender_id)
    if provider == "2factor":
        return TwoFactorSMSProvider(settings.sms_api_key, settings.sms_sender_id)
    return MockSMSProvider()


class SMSService:
    """Coordinates OTP and disaster alert SMS formatting and dispatch."""

    def __init__(self, provider: SMSProvider | None = None) -> None:
        self._provider = provider or build_sms_provider()

    @staticmethod
    def format_alert_message(
        location_label: str,
        hazard_type: HazardType,
        priority_level: str,
    ) -> str:
        """Format a concise, clearly-labelled AI-generated disaster SMS."""
        return (
            f"HIMA-RAKSHAK SMS\n"
            f"{priority_level} {hazard_type.value.upper()} RISK - {location_label}\n"
            f"{priority_level.title()} {hazard_type.value} risk detected. "
            f"Monitor official advisories and follow local emergency instructions.\n"
            f"AI-generated risk notification. Not an official government warning."
        )

    def send_otp(self, phone_number: str, otp_code: str) -> SMSDispatchResult:
        """Dispatch a 6-digit verification OTP without logging the OTP value."""
        message = (
            f"HIMA-RAKSHAK verification code: {otp_code}. "
            f"Valid for 5 minutes. Do not share this code."
        )
        result = self._provider.send(phone_number, message)
        logger.info("SMS OTP dispatch attempted (success=%s)", result.success)
        return result

    def send_alert(self, phone_number: str, message: str) -> SMSDispatchResult:
        """Dispatch a disaster alert SMS."""
        return self._provider.send(phone_number, message)
