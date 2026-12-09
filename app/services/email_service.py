"""Password-reset email sender supporting Resend HTTP API or standard SMTP."""

from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage
from typing import Callable, Optional

import httpx

RESEND_EMAILS_URL = "https://api.resend.com/emails"


class EmailServiceError(Exception):
    """Base error for email delivery failures."""


class EmailNotConfiguredError(EmailServiceError):
    """Raised when neither Resend nor SMTP env vars are set."""


class EmailDeliveryError(EmailServiceError):
    """Raised when upstream Resend or SMTP delivery fails."""


class EmailService:
    """Delivers password reset links via Resend API or SMTP (env vars read at call time)."""

    def __init__(self, client_factory: Optional[Callable[[], httpx.Client]] = None) -> None:
        self._client_factory = client_factory or (lambda: httpx.Client(timeout=15.0))

    @staticmethod
    def _get_resend_key() -> str:
        return (os.getenv("RESEND_API_KEY") or "").strip()

    @staticmethod
    def _get_smtp_config() -> tuple[str, int, str, str]:
        host = (os.getenv("SMTP_HOST") or "").strip()
        port_raw = (os.getenv("SMTP_PORT") or "587").strip()
        try:
            port = int(port_raw)
        except ValueError:
            port = 587
        user = (os.getenv("SMTP_USER") or "").strip()
        password = (os.getenv("SMTP_PASSWORD") or "").strip()
        return host, port, user, password

    def is_configured(self) -> bool:
        if self._get_resend_key():
            return True
        host, _, user, password = self._get_smtp_config()
        return bool(host and user and password)

    def send_password_reset_email(self, to_email: str, reset_url: str) -> None:
        resend_key = self._get_resend_key()
        from_addr = (os.getenv("EMAIL_FROM") or "Wally <onboarding@resend.dev>").strip()
        subject = "Reset your Wally password"
        text_body = (
            "You requested a password reset for your Wally Prototyping Assistant account.\n\n"
            f"Reset your password (valid for 15 minutes):\n{reset_url}\n\n"
            "If you did not request this, you can safely ignore this email."
        )
        html_body = (
            "<p>You requested a password reset for your <strong>Wally</strong> Prototyping Assistant account.</p>"
            f'<p><a href="{reset_url}">Click here to reset your password</a> (valid for 15 minutes).</p>'
            "<p>If you didn&rsquo;t request this, you can safely ignore this email.</p>"
        )

        if resend_key:
            try:
                with self._client_factory() as client:
                    resp = client.post(
                        RESEND_EMAILS_URL,
                        headers={
                            "Authorization": f"Bearer {resend_key}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "from": from_addr,
                            "to": [to_email],
                            "subject": subject,
                            "text": text_body,
                            "html": html_body,
                        },
                    )
                    resp.raise_for_status()
                return
            except Exception as exc:
                raise EmailDeliveryError(f"Resend email delivery failed: {exc}") from exc

        host, port, user, password = self._get_smtp_config()
        if host and user and password:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = (os.getenv("EMAIL_FROM") or user).strip()
            msg["To"] = to_email
            msg.set_content(text_body)
            msg.add_alternative(html_body, subtype="html")
            try:
                if port == 465:
                    with smtplib.SMTP_SSL(host, port, timeout=15) as server:
                        server.login(user, password)
                        server.send_message(msg)
                else:
                    with smtplib.SMTP(host, port, timeout=15) as server:
                        server.starttls()
                        server.login(user, password)
                        server.send_message(msg)
                return
            except Exception as exc:
                raise EmailDeliveryError(f"SMTP email delivery failed: {exc}") from exc

        raise EmailNotConfiguredError(
            "Password reset email isn't configured on this server yet. "
            "If your account uses Gmail or @g.hmc.edu, click 'Continue with Google' "
            "to sign straight in without a password."
        )
