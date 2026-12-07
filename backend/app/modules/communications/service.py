import re
import smtplib
import socket
import ssl
from email.headerregistry import Address
from email.message import EmailMessage
from html import escape
from ipaddress import ip_address

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import encryptor
from app.database.base import utcnow
from app.database.connection import engine
from app.modules.communications.models import (
    EmailOutbox,
    EmailTemplate,
    EmailTemplateVersion,
    SMTPSettings,
)
from app.modules.notifications.service import recipients
from app.modules.settings.models import PlatformSettings
from app.modules.tenants.models import Tenant, TenantSettings
from app.modules.users.models import User

VARIABLES = {
    "cliente",
    "servicios",
    "especialistas",
    "fecha",
    "hora",
    "direccion",
    "codigo",
    "llegada",
    "cancelacion",
    "negocio",
    "usuario",
    "plan",
    "monto",
    "moneda",
    "vencimiento",
    "enlace_invitacion",
    "enlace_recuperacion",
    "comprobante",
    "contacto",
}
MARKER = re.compile(r"\{\{([a-z_]+)\}\}")
TEMPLATES = {
    "appointment_reminder": "Recordatorio de cita",
    "appointment_confirmed": "Confirmación de cita",
    "appointment_requested": "Solicitud de cita pendiente",
    "appointment_deposit_required": "Anticipo requerido",
    "appointment_deposit_confirmed": "Anticipo recibido",
    "appointment_deposit_rejected": "Anticipo rechazado",
    "appointment_deposit_received": "Comprobante de anticipo registrado",
    "appointment_series_confirmed": "Serie de citas registrada",
    "appointment_rescheduled": "Cita reprogramada",
    "appointment_cancelled": "Cita cancelada",
    "appointment_slot_offered": "Horario disponible",
    "appointment_completed": "Cita completada",
    "welcome": "Bienvenida a Raíz Beauty",
    "owner_invite": "Invitación de propietario",
    "staff_invite": "Invitación de empleado",
    "password_reset": "Restablece tu contraseña",
    "email_verification": "Verifica tu correo",
    "trial_started": "Inició tu período de prueba",
    "trial_ending": "Tu período de prueba está por finalizar",
    "renewal_due": "Próximo vencimiento",
    "expired": "Suscripción vencida",
    "grace": "Inicio del período de gracia",
    "payment_confirmed": "Pago confirmado",
    "payment_rejected": "Pago rechazado",
    "renewed": "Suscripción renovada",
    "suspended": "Suscripción suspendida",
    "reactivated": "Suscripción reactivada",
    "plan_approved": "Cambio de plan aprobado",
    "plan_rejected": "Cambio de plan rechazado",
    "support_created": "Ticket de soporte recibido",
    "support_reply": "Respuesta de soporte",
    "support_resolved": "Ticket de soporte resuelto",
}


def render(value, variables):
    remainder = MARKER.sub("", value)
    if "{{" in remainder or "}}" in remainder or set(MARKER.findall(value)) - VARIABLES:
        raise HTTPException(422, "La plantilla contiene variables no permitidas.")
    return MARKER.sub(lambda match: str(variables.get(match[1], "")), value)


def seed_templates(db):
    existing = set(db.scalars(select(EmailTemplate.code)))
    for code, title in TEMPLATES.items():
        if code in existing:
            continue
        row = EmailTemplate(code=code, name=title)
        db.add(row)
        db.flush()
        body = title + "\n\n{{negocio}} {{usuario}}\n{{vencimiento}}"
        if code.endswith("invite"):
            body = title + "\n\n{{enlace_invitacion}}"
        elif code in {"password_reset", "email_verification"}:
            body = title + "\n\n{{enlace_recuperacion}}"
        db.add(EmailTemplateVersion(template_id=row.id, version=1, subject=title, body=body))


def template_version(db, identifier):
    query = select(EmailTemplateVersion).where(EmailTemplateVersion.template_id == identifier)
    return db.scalar(query.order_by(EmailTemplateVersion.version.desc()).limit(1))


def for_template(db, code, variables):
    row = db.scalar(select(EmailTemplate).where(EmailTemplate.code == code))
    version = template_version(db, row.id) if row else None
    if not version:
        return TEMPLATES[code], TEMPLATES[code]
    return render(version.subject, variables), render(version.body, variables)


def email_preference(db, tenant_id, code):
    if not tenant_id or code == "welcome" or code.startswith("support_"):
        return True
    return (
        db.scalar(
            select(TenantSettings.commercial_email).where(TenantSettings.tenant_id == tenant_id)
        )
        is not False
    )


def queue_tenant(db, tenant_id, code, key, *, values=None, user_ids=None):
    if not email_preference(db, tenant_id, code):
        return
    tenant = db.get(Tenant, tenant_id)
    general = db.scalar(select(PlatformSettings).where(PlatformSettings.key == "general"))
    general = general.value if general else {}
    contact = general.get("support_email") or general.get("support_phone") or ""
    for user_id in recipients(db, tenant_id, owners=True) if user_ids is None else set(user_ids):
        dedup_key = f"{code}:{key}:{user_id}"
        if db.scalar(select(EmailOutbox.id).where(EmailOutbox.dedup_key == dedup_key)):
            continue
        user = db.get(User, user_id)
        if user and user.active:
            subject, body = for_template(
                db,
                code,
                {
                    "negocio": tenant.name,
                    "usuario": user.name,
                    "contacto": contact,
                    **(values or {}),
                },
            )
            signature = (
                general.get("commercial_name") or general.get("platform_name") or "Raíz Beauty"
            )
            db.add(
                EmailOutbox(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    dedup_key=dedup_key,
                    template=code,
                    subject=" ".join(subject.splitlines())[:160],
                    body=f"{body}\n\n{signature}",
                    state="PENDING",
                    attempts=0,
                    next_attempt=utcnow(),
                )
            )


def get_settings_row(db):
    return db.scalar(select(SMTPSettings).where(SMTPSettings.slot == "default"))


def stored_settings():
    with Session(engine()) as db:
        return get_settings_row(db)


def smtp_available(db=None):
    config = settings()
    if config.environment == "testing":
        return False
    row = get_settings_row(db) if db is not None else stored_settings()
    return row.enabled if row else config.smtp_available


def resolve_host(host, port):
    allowed = {
        value.strip().lower().rstrip(".")
        for value in settings().smtp_allowed_hosts.split(",")
        if value.strip()
    }
    if host not in allowed or port not in {25, 465, 587, 2525}:
        raise HTTPException(422, "Usa un proveedor SMTP autorizado y un puerto SMTP válido.")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
    except OSError:
        raise HTTPException(503, "El proveedor SMTP no está disponible.") from None
    if not addresses or any(
        not ip_address(value).is_global or ip_address(value).is_multicast for value in addresses
    ):
        raise HTTPException(422, "El proveedor SMTP debe resolver a direcciones públicas.")
    return sorted(addresses)[0]


class PinnedSMTP(smtplib.SMTP):
    def __init__(self, address, *args, **kwargs):
        self.address = address
        super().__init__(*args, **kwargs)

    def _get_socket(self, host, port, timeout):
        return socket.create_connection((self.address, port), timeout, self.source_address)


class PinnedSMTPS(smtplib.SMTP_SSL):
    def __init__(self, address, *args, **kwargs):
        self.address = address
        super().__init__(*args, **kwargs)

    def _get_socket(self, host, port, timeout):
        sock = socket.create_connection((self.address, port), timeout, self.source_address)
        try:
            return self.context.wrap_socket(sock, server_hostname=host)
        except BaseException:
            sock.close()
            raise


def send_configured(row, recipient, subject, body, message_id=None):
    address = resolve_host(row.host, row.port)
    context = ssl.create_default_context()
    plain_permitted = not settings().secure and row.host in {
        value.strip() for value in settings().smtp_allowed_hosts.split(",")
    }
    if row.encryption == "PLAIN" and (not plain_permitted or row.username):
        raise HTTPException(
            422, "SMTP sin cifrado solo está permitido en desarrollo sin credenciales."
        )
    message = EmailMessage()
    message["To"] = recipient
    message["From"] = Address(display_name=row.sender_name, addr_spec=row.sender)
    message["Subject"] = subject
    if row.reply_to:
        message["Reply-To"] = row.reply_to
    if message_id:
        message["Message-ID"] = message_id
    message.set_content(body)
    safe_body = escape(body).replace("\n", "<br>")
    message.add_alternative(
        '<html lang="es"><body style="background:#141416;color:#F5F5F7;padding:24px;font:16px sans-serif">'
        '<main style="margin:auto;max-width:560px;background:#202024;padding:24px;border-radius:12px">'
        '<h1 style="color:#D4B5FF;font-size:22px">Raíz Beauty</h1><div>'
        + safe_body
        + "</div></main></body></html>",
        subtype="html",
    )
    try:
        connect = (
            PinnedSMTPS(address, row.host, row.port, timeout=row.timeout, context=context)
            if row.encryption == "TLS"
            else PinnedSMTP(address, row.host, row.port, timeout=row.timeout)
        )
        with connect as client:
            if row.encryption == "STARTTLS":
                client.starttls(context=context)
            if row.username:
                password = encryptor().decrypt(row.encrypted_password.encode()).decode()
                client.login(row.username, password)
            client.send_message(message)
    except Exception:
        raise HTTPException(503, "El servidor SMTP no aceptó el envío.") from None
