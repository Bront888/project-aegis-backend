"""Outbound email behind a small provider switch (EMAIL_PROVIDER)."""

import logging

import httpx

from app import config

logger = logging.getLogger("osbront.email")


def send_email(to: str, subject: str, text: str) -> bool:
    """Send one email. Returns True if handed to a provider.

    Never raises: a mail outage must not break the API request.
    """
    provider = config.EMAIL_PROVIDER

    if provider == "console":
        # Development only: prints the full message, including codes.
        logger.warning("EMAIL to=%s subject=%s\n%s", to, subject, text)
        return True

    if provider == "resend":
        if not config.RESEND_API_KEY:
            logger.error("EMAIL_PROVIDER=resend but RESEND_API_KEY is empty")
            return False
        try:
            response = httpx.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {config.RESEND_API_KEY}"},
                json={
                    "from": config.EMAIL_FROM,
                    "to": [to],
                    "subject": subject,
                    "text": text,
                },
                timeout=10,
            )
        except httpx.HTTPError:
            logger.exception("Email provider request failed")
            return False
        if response.status_code >= 300:
            logger.error("Email provider rejected message (%s)", response.status_code)
            return False
        return True

    logger.warning("Email not sent: EMAIL_PROVIDER=%s (subject=%s)", provider, subject)
    return False
