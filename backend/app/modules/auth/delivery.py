import smtplib
import ssl
from email.message import EmailMessage
from enum import StrEnum
from pathlib import Path
from urllib.parse import urlencode

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import ROOT, settings
from app.database.connection import engine
from app.modules.communications.service import (
    for_template,
    get_settings_row,
    send_configured,
    smtp_available,
)


class DeliveryStatus(StrEnum):
    UNKNOWN = "UNKNOWN"
    NOT_CONFIGURED = "NOT_CONFIGURED"
    NOT_REQUESTED = "NOT_REQUESTED"
    SENT = "SENT"
    FAILED = "FAILED"


def activation_link(route: str, token: str) -> str:
    return settings().app_origin + route + "#" + urlencode({"token": token})


def deliver_invitation(email: str, subject: str, route: str, token: str) -> DeliveryStatus:
    config = settings()
    if not smtp_available() and not (config.environment == "testing" and config.test_mailbox):
        return DeliveryStatus.NOT_CONFIGURED
    try:
        return deliver(email, subject, route, token, owner=True)
    except HTTPException:
        return DeliveryStatus.FAILED


def environment_message(email, subject, body, message_id=None):
    message = EmailMessage()
    message["To"] = email
    message["From"] = settings().smtp_from or "no-reply@raizbeauty.example"
    message["Subject"] = subject
    if message_id:
        message["Message-ID"] = message_id
    message.set_content(body, cte="quoted-printable")
    return message


def send_environment_message(email, subject, body, message_id=None):
    config = settings()
    message = environment_message(email, subject, body, message_id)
    try:
        with smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=8) as client:
            client.starttls(context=ssl.create_default_context())
            if config.smtp_username:
                client.login(config.smtp_username, config.smtp_password.get_secret_value())
            client.send_message(message)
    except (OSError, smtplib.SMTPException):
        raise HTTPException(503, "No se pudo enviar el correo en este momento.") from None


def deliver(email: str, subject: str, route: str, token: str, *, owner=False) -> DeliveryStatus:
    config = settings()
    link = activation_link(route, token)
    default_body = f"{subject}\n\n{link}\n\nRaíz Beauty · Raíz Digital"
    configured = None
    if config.environment != "testing":
        with Session(engine()) as db:
            configured = get_settings_row(db)
            if configured and configured.enabled:
                code = {
                    "invitation": "owner_invite" if owner else "staff_invite",
                    "invitacion": "owner_invite" if owner else "staff_invite",
                    "restablecer": "password_reset",
                    "verificar": "email_verification",
                }.get(route.strip("/"))
                if code:
                    subject, body = for_template(
                        db, code, {"enlace_invitacion": link, "enlace_recuperacion": link}
                    )
                    body = body if link in body else default_body
                else:
                    body = default_body
        if configured and configured.enabled:
            send_configured(configured, email, subject, body)
            return DeliveryStatus.SENT
    if configured is None and config.smtp_available:
        send_environment_message(email, subject, default_body)
        return DeliveryStatus.SENT
    if (config.environment == "development" and not owner) or (
        config.environment == "testing" and config.test_mailbox is not None
    ):
        from uuid import uuid4

        mailbox = ROOT / (
            config.test_mailbox if config.environment == "testing" else Path("var/mail")
        )
        mailbox.mkdir(parents=True, exist_ok=True)
        (mailbox / f"{uuid4()}.eml").write_bytes(
            environment_message(email, subject, default_body).as_bytes()
        )
    return DeliveryStatus.NOT_CONFIGURED
