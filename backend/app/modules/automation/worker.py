import argparse
import time
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import models  # noqa: F401
from app.database.base import utcnow
from app.database.connection import engine
from app.modules.audit.service import audit
from app.modules.automation.models import JobExecution, ScheduledJob
from app.modules.backups.models import BackupRecord
from app.modules.backups.service import delete_expired, make_backup, retention_boundary
from app.modules.billing.service import issue
from app.modules.commercial.models import ChangeRequest, Subscription
from app.modules.commercial.router import apply_request
from app.modules.commercial.service import (
    contract,
    effective_state,
    event,
    locked_tenant,
    subscription,
)
from app.modules.communications.models import EmailDelivery, EmailOutbox
from app.modules.communications.service import for_template, get_settings_row, send_configured
from app.modules.notifications.models import Notification
from app.modules.notifications.service import recipients
from app.modules.settings.models import PlatformSettings
from app.modules.tenants.models import Tenant
from app.modules.users.models import User


def provision(db):
    if not db.scalar(select(ScheduledJob.id).where(ScheduledJob.key == "subscriptions")):
        db.add(ScheduledJob(key="subscriptions", due_at=utcnow(), enabled=True))


def dedup(db, job, key):
    if db.scalar(select(JobExecution.id).where(JobExecution.dedup_key == key)):
        return False
    db.add(JobExecution(job_id=job.id, dedup_key=key, outcome="DONE"))
    db.flush()
    return True


def remind(db, job, row, code, title):
    key = f"{row.id}:{row.period_end.isoformat()}:{code}"
    if not dedup(db, job, key):
        return
    business = db.get(Tenant, row.tenant_id)
    event_template = {"GRACE_PERIOD": "grace", "EXPIRED": "expired", "PAST_DUE": "expired"}.get(
        code, "renewal_due"
    )
    dates = row.period_end.date().isoformat()
    for user_id in recipients(db, row.tenant_id, owners=True):
        db.add(
            Notification(
                tenant_id=row.tenant_id,
                user_id=user_id,
                title=title,
                body=f"{business.name} · Vencimiento {dates}",
                kind="COMMERCIAL",
                link="/app/suscripcion",
            )
        )
        user = db.get(User, user_id)
        subject, body = for_template(
            db,
            event_template,
            {"negocio": business.name, "usuario": user.name, "vencimiento": dates},
        )
        db.add(
            EmailOutbox(
                tenant_id=row.tenant_id,
                user_id=user_id,
                dedup_key=key + ":" + user_id,
                template=event_template,
                subject=subject,
                body=body,
                state="PENDING",
                attempts=0,
                next_attempt=utcnow(),
            )
        )


def commercial_tick(db, job, now):
    config = db.scalar(select(PlatformSettings).where(PlatformSettings.key == "commercial"))
    intervals = config.value.get("reminders", [7, 3, 1, 0]) if config else [7, 3, 1, 0]
    for entry in db.scalars(
        select(ChangeRequest).where(
            ChangeRequest.state == "SCHEDULED", ChangeRequest.effective_at <= now
        )
    ):
        locked_tenant(db, entry.tenant_id)
        try:
            with db.begin_nested():
                apply_request(db, subscription(db, entry.tenant_id), entry)
                audit(
                    db,
                    None,
                    "platform.scheduled_change_applied",
                    "subscription_change",
                    actor=entry.authorized_by,
                    tenant=entry.tenant_id,
                    record=entry.id,
                )
        except HTTPException as failure:
            entry.resolution = failure.detail
            entry.state = "BLOCKED"
    for row in db.scalars(
        select(Subscription).where(Subscription.state.not_in(["CANCELLED", "SUSPENDED"]))
    ):
        locked_tenant(db, row.tenant_id)
        db.refresh(row)
        state = effective_state(row, now)
        if state != row.state:
            previous = contract(row)
            row.state = state
            event(db, row, "CLOCK_TRANSITION", None, previous)
            audit(
                db,
                None,
                "platform.subscription_clock_transition",
                "subscription",
                tenant=row.tenant_id,
                record=row.id,
                details={"previous": previous["state"], "current": state},
            )
            if state in {"GRACE_PERIOD", "EXPIRED", "PAST_DUE"}:
                remind(
                    db,
                    job,
                    row,
                    state,
                    "Suscripción en gracia" if state == "GRACE_PERIOD" else "Suscripción vencida",
                )
        days = (row.period_end.date() - now.date()).days
        if days in intervals:
            remind(
                db,
                job,
                row,
                str(days),
                f"Vencimiento de suscripción en {days} días"
                if days
                else "Tu suscripción vence hoy",
            )
        automatic = row.automatic or (
            config is not None and config.value.get("automatic_documents", False)
        )
        if automatic and row.price_minor > 0 and days <= max(intervals, default=0):
            try:
                with db.begin_nested():
                    issue(db, row)
            except HTTPException as error:
                if error.status_code != 409:
                    raise


def process_jobs(*, force=False):
    now = utcnow()
    with Session(engine().execution_options(write=True), expire_on_commit=False) as db, db.begin():
        provision(db)
        query = select(ScheduledJob).where(ScheduledJob.enabled.is_(True)).with_for_update()
        if not force:
            query = query.where(ScheduledJob.due_at <= now)
        for job in db.scalars(query.order_by(ScheduledJob.key)):
            if job.key == "subscriptions":
                commercial_tick(db, job, now)
                job.due_at = now + timedelta(minutes=5)
            elif job.key == "backup":
                if dedup(db, job, "backup:" + now.date().isoformat()):
                    make_backup(db)
                    boundary = retention_boundary(db, now)
                    for row in db.scalars(
                        select(BackupRecord).where(
                            BackupRecord.deleted_at.is_(None), BackupRecord.created_at <= boundary
                        )
                    ):
                        delete_expired(db, row, now)
                        audit(
                            db, None, "platform.backup_retention_removed", "backup", record=row.id
                        )
                job.due_at = now + timedelta(days=1)
            job.last_run = now


def deliver_outbox(limit=20):
    # Lease messages for five minutes before releasing the write transaction.
    for _ in range(limit):
        with (
            Session(engine().execution_options(write=True), expire_on_commit=False) as db,
            db.begin(),
        ):
            config = get_settings_row(db)
            env_delivery = config is None and settings().smtp_available
            if not env_delivery and (not config or not config.enabled):
                return
            row = db.scalar(
                select(EmailOutbox)
                .where(
                    EmailOutbox.state.in_(["PENDING", "SENDING"]),
                    EmailOutbox.next_attempt <= utcnow(),
                )
                .order_by(EmailOutbox.next_attempt)
                .limit(1)
                .with_for_update()
            )
            if row is None:
                return
            user = db.get(User, row.user_id)
            if not user or not user.active:
                row.state = "FAILED"
                continue
            row.state = "SENDING"
            row.attempts += 1
            row.next_attempt = utcnow() + timedelta(minutes=5)
        try:
            if config:
                send_configured(
                    config, user.email, row.subject, row.body, f"<{row.id}@raizbeauty.local>"
                )
            else:
                from app.modules.auth.delivery import send_environment_message

                send_environment_message(
                    user.email, row.subject, row.body, f"<{row.id}@raizbeauty.local>"
                )
            result = "SENT"
        except HTTPException:
            result = "FAILED"
        with Session(engine().execution_options(write=True)) as db, db.begin():
            record = db.get(EmailOutbox, row.id)
            if record.attempts == row.attempts and record.state == "SENDING":
                record.state = result if result == "SENT" or record.attempts >= 5 else "PENDING"
                record.next_attempt = utcnow() + timedelta(minutes=min(60, 2**record.attempts))
            db.add(EmailDelivery(outbox_id=row.id, operation="WORKER", outcome=result))


def main():
    parser = argparse.ArgumentParser(description="Procesamiento comercial de Raíz Beauty")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    if args.once:
        process_jobs(force=args.force)
        deliver_outbox()
        return
    while True:
        try:
            process_jobs(force=args.force)
            deliver_outbox()
        except HTTPException:
            print("El worker encontró una tarea que requiere atención.", flush=True)
        time.sleep(30)


if __name__ == "__main__":
    main()
