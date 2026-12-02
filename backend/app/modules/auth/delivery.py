import smtplib
import ssl
from email.message import EmailMessage
from enum import StrEnum
from pathlib import Path
from urllib.parse import urlencode

from fastapi import HTTPException

from app.core.config import ROOT, settings


class DeliveryStatus(StrEnum):
    UNKNOWN = "UNKNOWN"
    NOT_CONFIGURED = "NOT_CONFIGURED"
    NOT_REQUESTED = "NOT_REQUESTED"
    SENT = "SENT"


def activation_link(route: str, token: str) -> str:
    return settings().app_origin + route + "#" + urlencode({"token": token})


def deliver_invitation(email: str, subject: str, route: str, token: str) -> DeliveryStatus:
    config = settings()
    if not config.smtp_available and not (config.environment == "testing" and config.test_mailbox):
        return DeliveryStatus.NOT_CONFIGURED
    return deliver(email, subject, route, token)


def deliver(email: str, subject: str, route: str, token: str) -> DeliveryStatus:
    config = settings()
    link = activation_link(route, token)
    message = EmailMessage()
    message["To"] = email
    message["From"] = config.smtp_from or "no-reply@raizbeauty.example"
    message["Subject"] = subject
    message.set_content(
        f"{subject}\n\n{link}\n\nRaíz Beauty · Raíz Digital", cte="quoted-printable"
    )
    if config.smtp_available:
        try:
            with smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=8) as client:
                client.starttls(context=ssl.create_default_context())
                if config.smtp_username:
                    client.login(config.smtp_username, config.smtp_password.get_secret_value())
                client.send_message(message)
        except (OSError, smtplib.SMTPException):
            raise HTTPException(503, "No se pudo enviar el correo en este momento.") from None
        return DeliveryStatus.SENT
    elif config.environment == "development" or (
        config.environment == "testing" and config.test_mailbox is not None
    ):
        from uuid import uuid4

        # Local fallback for the existing account flows and isolated tests.
        mailbox = ROOT / (
            config.test_mailbox if config.environment == "testing" else Path("var/mail")
        )
        mailbox.mkdir(parents=True, exist_ok=True)
        (mailbox / f"{uuid4()}.eml").write_bytes(message.as_bytes())
    return DeliveryStatus.NOT_CONFIGURED
