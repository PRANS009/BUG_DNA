"""Configurable email delivery with SMTP, local capture mailbox, and safe disabled mode."""

import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from threading import Lock

logger = logging.getLogger("bugdna.mail")


@dataclass(frozen=True)
class CapturedEmail:
    to_email: str
    subject: str
    body_text: str
    reset_url: str


class MailDeliveryError(RuntimeError):
    """Raised when configured mail transport fails."""


class MailService:
    def __init__(self, settings):
        self.settings = settings
        self._lock = Lock()
        self.captured: list[CapturedEmail] = []

    def send_password_reset(self, to_email: str, reset_url: str, ttl_minutes: int) -> bool:
        """Send a password reset email. Returns True if delivered, False if unconfigured/failed."""
        mode = self.settings.mail_mode
        subject = "BugDNA AI — Reset your password"
        body_text = (
            "You requested a password reset for your BugDNA AI account.\n\n"
            f"Open this link to set a new password (expires in {ttl_minutes} minutes):\n"
            f"{reset_url}\n\n"
            "If you did not request this change, you can safely ignore this email."
        )

        if mode == "disabled":
            logger.error(
                "Password reset email delivery is unconfigured (MAIL_MODE=disabled)."
            )
            return False

        if mode == "capture":
            with self._lock:
                if len(self.captured) >= 100:
                    self.captured.pop(0)
                self.captured.append(
                    CapturedEmail(
                        to_email=to_email,
                        subject=subject,
                        body_text=body_text,
                        reset_url=reset_url,
                    )
                )
            return True

        # mode == "smtp"
        if not self.settings.smtp_host:
            logger.error("SMTP mail delivery failed: SMTP_HOST is not configured.")
            return False

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self.settings.smtp_from_email
        msg["To"] = to_email
        msg.set_content(body_text)

        try:
            if self.settings.smtp_port == 465 and self.settings.smtp_use_tls:
                with smtplib.SMTP_SSL(
                    self.settings.smtp_host, self.settings.smtp_port, timeout=10
                ) as client:
                    if self.settings.smtp_username:
                        client.login(
                            self.settings.smtp_username, self.settings.smtp_password
                        )
                    client.send_message(msg)
            else:
                with smtplib.SMTP(
                    self.settings.smtp_host, self.settings.smtp_port, timeout=10
                ) as client:
                    if self.settings.smtp_use_tls:
                        client.starttls()
                    if self.settings.smtp_username:
                        client.login(
                            self.settings.smtp_username, self.settings.smtp_password
                        )
                    client.send_message(msg)
            return True
        except (smtplib.SMTPException, OSError) as exc:
            logger.error("SMTP mail delivery failed (%s)", type(exc).__name__)
            return False
