from datetime import timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select, update

from app.modules.appointments import models as a
from app.modules.appointments.messages import queue
from app.modules.appointments.realtime import signal
from app.modules.appointments.service import log_event, release, settings
from app.modules.communications.service import queue_tenant
from app.modules.notifications.models import Notification
from app.modules.notifications.service import recipients
from app.modules.tenants.models import Tenant


def booking_tick(db, job, now, dedup):
    holds = list(
        db.scalars(select(a.Hold).where(a.Hold.status == "ACTIVE", a.Hold.expires_at <= now))
    )
    for hold in holds:
        hold.status = "EXPIRED"
        signal(db, hold.tenant_id, hold.branch_id, "reservation_hold.expired")
        release(db, a.Allocation.hold_id == hold.id)
        db.execute(
            update(a.WaitlistEntry)
            .filter_by(hold_id=hold.id, status="OFFERED")
            .where(a.WaitlistEntry.expires_at > now)
            .values(status="WAITING", hold_id=None)
        )
    db.execute(
        update(a.WaitlistEntry)
        .where(
            a.WaitlistEntry.expires_at <= now, a.WaitlistEntry.status.in_(["WAITING", "OFFERED"])
        )
        .values(status="EXPIRED")
    )
    for row in db.scalars(
        select(a.Appointment).where(
            a.Appointment.expires_at <= now,
            a.Appointment.status.in_(["PENDING_CONFIRMATION", "PENDING_DEPOSIT"]),
        )
    ):
        before = row.status
        row.status, row.expires_at, row.cancelled_at = "CANCELLED", None, now
        row.cancellation_reason = "Venció el plazo de confirmación"
        row.version += 1
        release(db, a.Allocation.appointment_id == row.id)
        db.execute(
            update(a.Deposit)
            .filter_by(appointment_id=row.id, status="CONFIRMED")
            .values(status="REFUND_REQUIRED")
        )
        log_event(db, row, None, None, "expired", before=before, after=row.status)
    policies = {}
    for row in db.scalars(
        select(a.Appointment)
        .join(Tenant, Tenant.id == a.Appointment.tenant_id)
        .where(
            a.Appointment.status == "CONFIRMED",
            a.Appointment.start > now,
            a.Appointment.start <= now + timedelta(days=7),
            Tenant.status == "ACTIVE",
        )
    ):
        if row.tenant_id not in policies:
            policies[row.tenant_id] = settings(db, row.tenant_id)
        due = [
            minutes
            for minutes in policies[row.tenant_id].reminder_minutes
            if now >= row.start - timedelta(minutes=minutes)
        ]
        if not due:
            continue
        key = f"appointment:{row.id}:{row.start.isoformat()}:{min(due)}"
        if not dedup(db, job, key):
            continue
        date = row.start.astimezone(ZoneInfo(row.timezone)).strftime("%d/%m/%Y %H:%M")
        for user in recipients(db, row.tenant_id, owners=True):
            db.add(
                Notification(
                    tenant_id=row.tenant_id,
                    user_id=user,
                    title="Recordatorio de cita",
                    body=f"Cita {row.code} · {date}",
                    kind="BOOKING",
                    link="/app/agenda",
                )
            )
        queue_tenant(db, row.tenant_id, "appointment_reminder", key, values={"vencimiento": date})
        queue(
            db,
            row.tenant_id,
            row.branch_id,
            row.customer_id,
            "appointment_reminder",
            key,
            appointment=row,
            expires=row.start,
        )
