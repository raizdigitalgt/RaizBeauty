from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import EmailStr, Field, SecretStr
from sqlalchemy import select

from app.core.config import settings
from app.core.security import encryptor
from app.database.base import utcnow
from app.dependencies.access import DB, require_platform
from app.modules.audit.service import audit
from app.modules.auth.service import throttle
from app.modules.commercial.service import model_view
from app.modules.communications.models import (
    EmailDelivery,
    EmailOutbox,
    EmailTemplate,
    EmailTemplateVersion,
    SMTPSettings,
)
from app.modules.communications.service import (
    get_settings_row,
    render,
    resolve_host,
    send_configured,
    template_version,
)
from app.shared.api import Input, Page, required

router = APIRouter(prefix="/platform", tags=["Correo electrónico"])
Pagination = Annotated[Page, Depends()]


class SMTPInput(Input):
    host: str = Field(max_length=253, pattern=r"^[a-zA-Z0-9.-]+$")
    port: int = Field(ge=1, le=65535)
    username: str = Field(default="", max_length=254)
    password: SecretStr | None = None
    encryption: Literal["STARTTLS", "TLS", "PLAIN"]
    sender: EmailStr
    sender_name: str = Field(default="Raíz Beauty", max_length=120, pattern=r"^[^\r\n]*$")
    reply_to: EmailStr | None = None
    timeout: int = Field(default=8, ge=2, le=20)
    enabled: bool = True


class MailTest(Input):
    recipient: EmailStr


class TemplateInput(Input):
    subject: str = Field(min_length=2, max_length=160, pattern=r"^[^\r\n]+$")
    body: str = Field(min_length=2, max_length=8000)


class Preview(Input):
    values: dict[str, str] = Field(default_factory=dict, max_length=10)


def smtp_view(row):
    if not row:
        return {
            "enabled": settings().smtp_available,
            "source": "ENVIRONMENT",
            "has_password": False,
        }
    return {
        **model_view(row, "encrypted_password", "slot"),
        "source": "DATABASE",
        "has_password": bool(row.encrypted_password),
    }


@router.get("/settings/smtp")
def smtp(db: DB, _account=require_platform("platform.smtp.manage")):
    return smtp_view(get_settings_row(db))


@router.put("/settings/smtp")
def save_smtp(
    body: SMTPInput, db: DB, request: Request, account=require_platform("platform.smtp.manage")
):
    host = body.host.lower().rstrip(".")
    if (
        settings().secure
        and body.encryption == "PLAIN"
        or body.encryption == "PLAIN"
        and body.username
    ):
        raise HTTPException(422, "Selecciona cifrado para esta conexión SMTP.")
    if body.enabled:
        resolve_host(host, body.port)
    row = get_settings_row(db)
    if row is None:
        row = SMTPSettings(slot="default")
        db.add(row)
    password = body.password.get_secret_value() if body.password else None
    if password is not None:
        if not 1 <= len(password) <= 512:
            raise HTTPException(422, "La longitud de la contraseña SMTP no es válida.")
        row.encrypted_password = encryptor().encrypt(password.encode()).decode()
    if body.enabled and body.username and not row.encrypted_password:
        raise HTTPException(422, "Ingresa la contraseña SMTP.")
    for key, value in body.model_dump(exclude={"host", "password"}).items():
        setattr(row, key, value)
    row.host = host
    row.last_test = None
    row.last_test_at = None
    db.flush()
    audit(
        db, request, "platform.smtp_updated", "smtp_settings", actor=account.user.id, record=row.id
    )
    db.commit()
    return smtp_view(row)


@router.post("/settings/smtp/test")
def test_smtp(
    body: MailTest, db: DB, request: Request, account=require_platform("platform.smtp.test")
):
    throttle(db, "smtp_test", account.user.id, 4, commit=True)
    row = required(get_settings_row(db))
    result = "SENT"
    try:
        send_configured(
            row, body.recipient, "Prueba de Raíz Beauty", "El servidor aceptó el mensaje de prueba."
        )
    except HTTPException:
        result = "FAILED"
    row.last_test, row.last_test_at = result, utcnow()
    db.add(
        EmailDelivery(
            actor_id=account.user.id,
            operation="SMTP_TEST",
            outcome=result,
            error_code="SMTP_UNAVAILABLE" if result == "FAILED" else None,
        )
    )
    audit(
        db,
        request,
        "platform.smtp_tested",
        "smtp_settings",
        actor=account.user.id,
        record=row.id,
        result="success" if result == "SENT" else "failure",
    )
    db.commit()
    return {"outcome": result}


@router.get("/email-templates")
def templates(
    db: DB, page: Pagination, _account=require_platform("platform.email_templates.manage")
):
    return page.run(
        db,
        select(EmailTemplate).order_by(EmailTemplate.name),
        lambda row: {**model_view(row), "current": model_view(template_version(db, row.id))},
    )


@router.patch("/email-templates/{identifier}")
def save_template(
    identifier: UUID,
    body: TemplateInput,
    request: Request,
    db: DB,
    account=require_platform("platform.email_templates.manage"),
):
    row = required(
        db.scalar(
            select(EmailTemplate).where(EmailTemplate.id == str(identifier)).with_for_update()
        )
    )
    render(body.subject, {})
    render(body.body, {})
    marker = (
        "{{enlace_invitacion}}"
        if row.code.endswith("invite")
        else "{{enlace_recuperacion}}"
        if row.code in {"password_reset", "email_verification"}
        else None
    )
    if marker and (marker not in body.body or marker in body.subject):
        raise HTTPException(422, "El enlace debe aparecer en el cuerpo del correo.")
    version = EmailTemplateVersion(
        template_id=row.id,
        version=template_version(db, row.id).version + 1,
        author_id=account.user.id,
        **body.model_dump(),
    )
    db.add(version)
    audit(
        db,
        request,
        "platform.email_template_updated",
        "email_template",
        actor=account.user.id,
        record=row.id,
    )
    db.commit()
    return model_view(version)


@router.post("/email-templates/{identifier}/preview")
def preview(
    identifier: UUID,
    body: Preview,
    db: DB,
    _account=require_platform("platform.email_templates.manage"),
):
    row = required(template_version(db, str(identifier)))
    values = {key: value[:400] for key, value in body.values.items()}
    return {"subject": render(row.subject, values), "body": render(row.body, values)}


@router.get("/email-deliveries")
def deliveries(
    db: DB, page: Pagination, _account=require_platform("platform.email_templates.manage")
):
    def delivery_view(row):
        queued = db.get(EmailOutbox, row.outbox_id) if row.outbox_id else None
        return {**model_view(row), "queue_state": queued.state if queued else None}

    return page.run(
        db, select(EmailDelivery).order_by(EmailDelivery.created_at.desc()), delivery_view
    )


@router.get("/email-outbox")
def outbox(db: DB, page: Pagination, _account=require_platform("platform.email_templates.manage")):
    return page.run(
        db,
        select(EmailOutbox).order_by(EmailOutbox.created_at.desc()),
        lambda row: model_view(row, "body", "subject", "dedup_key", "user_id"),
    )


@router.post("/email-deliveries/{identifier}/retry")
def retry_delivery(
    identifier: UUID, db: DB, request: Request, account=require_platform("platform.smtp.test")
):
    delivery = required(db.get(EmailDelivery, str(identifier)))
    row = required(
        db.scalar(select(EmailOutbox).where(EmailOutbox.id == delivery.outbox_id).with_for_update())
    )
    if row.state != "FAILED":
        raise HTTPException(409, "Solo puede reintentarse un envío agotado.")
    row.attempts, row.next_attempt, row.state = 0, utcnow(), "PENDING"
    audit(
        db,
        request,
        "platform.email_delivery_retried",
        "email_outbox",
        actor=account.user.id,
        tenant=row.tenant_id,
        record=row.id,
    )
    db.commit()
    return {"state": row.state}


@router.post("/email-templates/{identifier}/test")
def test_template(
    identifier: UUID,
    body: MailTest,
    request: Request,
    db: DB,
    account=require_platform("platform.smtp.test"),
    _editor=require_platform("platform.email_templates.manage"),
):
    row = required(template_version(db, str(identifier)))
    smtp_row = get_settings_row(db)
    if not smtp_row or not smtp_row.enabled:
        raise HTTPException(409, "Configura y habilita SMTP antes de enviar una prueba.")
    throttle(db, "smtp_test", account.user.id, 4, commit=True)
    values = {
        "negocio": "Salón de ejemplo",
        "usuario": "Usuario de prueba",
        "plan": "Pro",
        "monto": "120.00",
        "moneda": "GTQ",
        "vencimiento": "30/06/2030",
        "enlace_invitacion": "https://example.com/invitacion",
        "enlace_recuperacion": "https://example.com/recuperacion",
        "comprobante": "PRUEBA-001",
        "contacto": "contacto@example.com",
    }
    result = "SENT"
    try:
        send_configured(
            smtp_row,
            body.recipient,
            "[Prueba] " + render(row.subject, values),
            render(row.body, values),
        )
    except HTTPException:
        result = "FAILED"
    db.add(
        EmailDelivery(
            actor_id=account.user.id,
            operation="TEMPLATE_TEST",
            outcome=result,
            error_code="SMTP_UNAVAILABLE" if result == "FAILED" else None,
        )
    )
    audit(
        db,
        request,
        "platform.email_template_tested",
        "email_template",
        actor=account.user.id,
        record=str(identifier),
        result="success" if result == "SENT" else "failure",
    )
    db.commit()
    return {"outcome": result}
