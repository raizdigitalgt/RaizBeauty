from datetime import timedelta
from json import dumps, loads
from zoneinfo import ZoneInfo

from cryptography.fernet import InvalidToken
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings as config
from app.core.security import encryptor
from app.database.base import utcnow
from app.database.connection import engine
from app.modules.appointments.models import Appointment, AppointmentService, CustomerMessage
from app.modules.auth.delivery import send_environment_message
from app.modules.communications.service import (
    TEMPLATES,
    for_template,
    get_settings_row,
    render,
    send_configured,
)
from app.modules.operations import models as m
from app.modules.operations.router import policy
from app.modules.operations.schemas import Booking
from app.modules.operations.service import consent_active
from app.modules.tenants.models import Branch, Tenant

EVENTS = {
    "created": "appointment_confirmed",
    "confirm": "appointment_confirmed",
    "rescheduled": "appointment_rescheduled",
    "cancel": "appointment_cancelled",
    "expired": "appointment_cancelled",
    "complete": "appointment_completed",
    "deposit_recorded": "appointment_deposit_received",
    "series_created": "appointment_series_confirmed",
}


def queue(
    db,
    tenant_id,
    branch_id,
    customer_id,
    kind,
    key,
    *,
    appointment=None,
    start=None,
    due=None,
    expires=None,
):
    tenant = db.get(Tenant, tenant_id)
    customer = db.get(m.Customer, customer_id)
    email = customer.data.get("email") if customer else None
    if not email or tenant.is_demo or email.lower().endswith(".example"):
        return
    if kind == "appointment_reminder" and not consent_active(
        db, tenant_id, customer_id, "REMINDERS"
    ):
        return
    if db.scalar(select(CustomerMessage.id).filter_by(key=key)):
        return
    branch = db.get(Branch, branch_id)
    at = (start or appointment.start).astimezone(ZoneInfo(branch.timezone))
    prefs = policy(db, tenant_id, "booking")
    rules = Booking.model_validate(prefs.data if prefs else {})
    rows = (
        list(db.scalars(select(AppointmentService).filter_by(appointment_id=appointment.id)))
        if appointment
        else []
    )
    variables = {
        "negocio": tenant.name,
        "cliente": customer.name,
        "codigo": appointment.code if appointment else "",
        "servicios": ", ".join(step.snapshot["service_name"] for step in rows),
        "especialistas": ", ".join(step.snapshot["specialist_name"] for step in rows),
        "fecha": at.strftime("%d/%m/%Y"),
        "hora": at.strftime("%H:%M"),
        "direccion": branch.address,
        "contacto": branch.phone,
        "llegada": rules.arrival_instructions,
        "cancelacion": rules.cancellation,
        "vencimiento": at.strftime("%d/%m/%Y %H:%M"),
    }
    custom = rules.appointment_templates.get(kind)
    subject, body = (
        tuple(render(value, variables) for value in custom)
        if custom
        else for_template(db, kind, variables)
    )
    if not custom:
        body = f"{body}\n\n{tenant.name} · {variables['codigo']}\n{variables['fecha']} {variables['hora']}\n{branch.address}"
    payload = (
        encryptor()
        .encrypt(
            dumps(
                {"email": email, "subject": " ".join(subject.splitlines())[:160], "body": body}
            ).encode()
        )
        .decode()
    )
    now = utcnow()
    db.add(
        CustomerMessage(
            tenant_id=tenant_id,
            customer_id=customer_id,
            appointment_id=appointment.id if appointment else None,
            kind=kind,
            key=key,
            payload=payload,
            due_at=due or now,
            expires_at=expires or now + timedelta(days=3),
        )
    )


def appointment_message(db, row, event, details):
    if event in {"rescheduled", "cancel", "complete", "no_show", "expired"}:
        db.execute(
            update(CustomerMessage)
            .where(
                CustomerMessage.appointment_id == row.id,
                CustomerMessage.kind == "appointment_reminder",
                CustomerMessage.status == "PENDING",
            )
            .values(
                status="SKIPPED",
                payload="",
                processed_at=utcnow(),
                error_code="APPOINTMENT_CHANGED",
            )
        )
    kind = EVENTS.get(event)
    if event == "created":
        kind = {
            "PENDING_CONFIRMATION": "appointment_requested",
            "PENDING_DEPOSIT": "appointment_deposit_required",
        }.get(row.status, kind)
    if event == "deposit_reviewed":
        kind = (
            "appointment_deposit_confirmed"
            if details.get("status") == "CONFIRMED"
            else "appointment_deposit_rejected"
        )
    if kind in TEMPLATES:
        queue(
            db,
            row.tenant_id,
            row.branch_id,
            row.customer_id,
            kind,
            f"{row.id}:{row.version}:{kind}",
            appointment=row,
        )


def deliver_customer_messages(limit=20):
    for _ in range(limit):
        with (
            Session(engine().execution_options(write=True), expire_on_commit=False) as db,
            db.begin(),
        ):
            now = utcnow()
            db.execute(
                update(CustomerMessage)
                .where(
                    CustomerMessage.status.in_(["PENDING", "SENDING"]),
                    CustomerMessage.expires_at <= now,
                )
                .values(status="SKIPPED", payload="", processed_at=now, error_code="EXPIRED")
            )
            smtp = get_settings_row(db)
            if not ((smtp and smtp.enabled) or (smtp is None and config().smtp_available)):
                return
            row = db.scalar(
                select(CustomerMessage)
                .where(
                    CustomerMessage.status.in_(["PENDING", "SENDING"]),
                    CustomerMessage.due_at <= now,
                )
                .order_by(CustomerMessage.due_at, CustomerMessage.id)
                .limit(1)
            )
            if not row:
                return
            tenant = db.get(Tenant, row.tenant_id)
            appointment = db.get(Appointment, row.appointment_id) if row.appointment_id else None
            if (
                tenant.status != "ACTIVE"
                or tenant.is_demo
                or (
                    row.kind == "appointment_reminder"
                    and (
                        not appointment
                        or appointment.status != "CONFIRMED"
                        or appointment.start <= now
                        or not consent_active(db, row.tenant_id, row.customer_id, "REMINDERS")
                    )
                )
            ):
                row.status, row.payload, row.processed_at, row.error_code = (
                    "SKIPPED",
                    "",
                    now,
                    "INELIGIBLE",
                )
                continue
            row.status, row.due_at = "SENDING", now + timedelta(minutes=5)
            row.attempts += 1
        error = None
        try:
            payload = loads(encryptor().decrypt(row.payload.encode()))
            args = (
                payload["email"],
                payload["subject"],
                payload["body"],
                f"<booking-{row.id}@raizbeauty.local>",
            )
            if smtp:
                send_configured(smtp, *args)
            else:
                send_environment_message(*args)
        except (HTTPException, InvalidToken):
            error = "SMTP_UNAVAILABLE"
        with Session(engine().execution_options(write=True)) as db, db.begin():
            current = db.get(CustomerMessage, row.id)
            if current.status != "SENDING" or current.attempts != row.attempts:
                continue
            current.error_code, current.processed_at = error, utcnow()
            current.status = ("FAILED" if row.attempts >= 5 else "PENDING") if error else "SENT"
            current.due_at = utcnow() + timedelta(minutes=min(60, 2**row.attempts))
            if current.status in {"SENT", "FAILED"}:
                current.payload = ""
