"""Backend-only Brevo transactional email delivery."""

from __future__ import annotations

import logging

import httpx

from app.core.config import Settings
from app.core.exceptions import ServiceUnavailableAppError

logger = logging.getLogger(__name__)


async def send_verification_otp(settings: Settings, email: str, otp: str) -> None:
    """Deliver an email verification code without logging credentials or code."""
    if not settings.brevo_api_key or not settings.brevo_sender_email:
        logger.warning("Brevo verification email unavailable: sender configuration missing")
        raise ServiceUnavailableAppError("Email verification is temporarily unavailable.")
    payload = {
        "sender": {"name": settings.brevo_sender_name, "email": settings.brevo_sender_email},
        "to": [{"email": email}],
        "subject": "Your MediaGuard AI verification code",
        "textContent": f"Your verification code is {otp}. It expires in 10 minutes.",
    }
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                "https://api.brevo.com/v3/smtp/email",
                headers={"accept": "application/json", "api-key": settings.brevo_api_key},
                json=payload,
            )
            response.raise_for_status()
        logger.info("Brevo verification email accepted")
    except httpx.HTTPStatusError as exc:
        logger.warning("Brevo verification email rejected (HTTP %s)", exc.response.status_code)
        raise ServiceUnavailableAppError("Email verification is temporarily unavailable.") from exc
    except httpx.HTTPError as exc:
        logger.warning("Brevo verification email failed (%s)", type(exc).__name__)
        raise ServiceUnavailableAppError("Email verification is temporarily unavailable.") from exc
