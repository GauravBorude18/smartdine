"""Pluggable OTP delivery providers for development and production SMS."""

import json
import logging
import urllib.request
from abc import ABC, abstractmethod

from django.conf import settings

logger = logging.getLogger("smartdine.otp")


class BaseOTPProvider(ABC):
    """Abstract provider interface for sending customer verification OTPs."""

    @abstractmethod
    def send_otp(self, mobile_number: str, otp: str) -> None:
        """Dispatch the one-time passcode to the given normalized mobile number."""


class ConsoleOTPProvider(BaseOTPProvider):
    """Development provider that prints the OTP to the Django console logger."""

    def send_otp(self, mobile_number: str, otp: str) -> None:
        logger.warning("[DEV OTP] Customer=%s OTP=%s", mobile_number, otp)
        print(f"[SmartDine ConsoleOTPProvider] Mobile: {mobile_number} | OTP: {otp}")


class MSG91OTPProvider(BaseOTPProvider):
    """Production SMS provider integration via MSG91 OTP API."""

    API_URL = "https://control.msg91.com/api/v5/otp"

    def send_otp(self, mobile_number: str, otp: str) -> None:
        auth_key = getattr(settings, "MSG91_AUTH_KEY", "")
        template_id = getattr(settings, "MSG91_TEMPLATE_ID", "")
        if not auth_key or not template_id:
            raise RuntimeError("MSG91 credentials are not configured.")

        payload = json.dumps(
            {
                "template_id": template_id,
                "mobile": mobile_number.lstrip("+"),
                "otp": otp,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            self.API_URL,
            data=payload,
            headers={
                "authkey": auth_key,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status >= 400:
                raise RuntimeError(f"MSG91 OTP send failed with HTTP {resp.status}.")


def get_otp_provider() -> BaseOTPProvider:
    """Resolve active OTP provider from settings.OTP_PROVIDER."""
    provider_name = getattr(settings, "OTP_PROVIDER", "console").strip().lower()
    if provider_name == "msg91":
        return MSG91OTPProvider()
    return ConsoleOTPProvider()
