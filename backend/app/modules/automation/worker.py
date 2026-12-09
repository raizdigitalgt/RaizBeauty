import argparse
import time
from datetime import timedelta
from logging import ERROR

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.observability import operation_log
from app.database import models  # noqa: F401
from app.database.base import utcnow
from app.database.connection import engine
from app.modules.appointments.automation import booking_tick
from app.modules.appointments.messages import deliver_customer_messages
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
from app.modules.communications.service import (
    email_preference,
    get_settings_row,
    queue_tenant,
    send_configured,
)
from app.modules.inventory.automation import inventory_tick
from app.modules.notifications.models import Notification
from app.modules.notifications.service import recipients
from app.modules.pos.service import sync_accounts
from app.modules.settings.models import PlatformSettings
from app.modules.tenants.models import Tenant, TenantMembership
from app.modules.users.models import User


def provision(db):
    if not db.scalar(select(ScheduledJob.id).where(ScheduledJob.key == "subscriptions")):
        db.add(ScheduledJob(key="subscriptions", due_at=utcnow(), enabled=True))
    if not db.scalar(select(ScheduledJob.id).where(ScheduledJob.key == "appointments")):
        db.add(ScheduledJob(key="appointments", due_at=utcnow(), enabled=True))
    if not db.scalar(select(ScheduledJob.id).where(ScheduledJob.key == "sale_accounts")):
        db.add(ScheduledJob(key="sale_accounts", due_at=utcnow(), enabled=True))
    if not db.scalar(select(ScheduledJob.id).where(ScheduledJob.key == "inventory")):
        db.add(ScheduledJob(key="inventory", due_at=utcnow(), enabled=True))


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
        code, "trial_ending" if row.state == "TRIALING" else "renewal_due"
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
    queue_tenant(db, row.tenant_id, event_template, key, values={"vencimiento": dates})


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
    completed = True
    with Session(engine().execution_options(write=True), expire_on_commit=False) as db, db.begin():
        provision(db)
        query = select(ScheduledJob).where(ScheduledJob.enabled.is_(True)).with_for_update()
        if not force:
            query = query.where(ScheduledJob.due_at <= now)
        for job in db.scalars(query.order_by(ScheduledJob.key)):
            try:
                with db.begin_nested():
                    run_job(db, job, now)
                job.last_success_at, job.last_outcome = now, "DONE"
            except Exception as failure:
                completed = False
                job.last_outcome = "FAILED"
                job.due_at = now + timedelta(minutes=1)
                db.add(
                    JobExecution(
                        job_id=job.id,
                        dedup_key=f"failure:{job.id}:{now.isoformat()}",
                        outcome="FAILED",
                    )
                )
                operation_log(
                    "job_failed", level=ERROR, job=job.key, error_type=type(failure).__name__
                )
            job.last_run = now
    return completed


def run_job(db, job, now):
    if job.key == "sale_accounts":
        sync_accounts(db)
        job.due_at = now + timedelta(minutes=1)
    elif job.key == "appointments":
        booking_tick(db, job, now, dedup)
        job.due_at = now + timedelta(minutes=1)
    elif job.key == "inventory":
        inventory_tick(db, job, now, dedup)
        job.due_at = now + timedelta(minutes=5)
    elif job.key == "subscriptions":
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
                audit(db, None, "platform.backup_retention_removed", "backup", record=row.id)
        job.due_at = now + timedelta(days=1)


def heartbeat(outcome):
    now = utcnow()
    with Session(engine().execution_options(write=True)) as db, db.begin():
        row = db.scalar(select(ScheduledJob).where(ScheduledJob.key == "worker").with_for_update())
        if row is None:
            row = ScheduledJob(key="worker", enabled=False, due_at=now)
            db.add(row)
        row.last_run = now
        row.last_outcome = outcome
        if outcome in {"DONE", "MANUAL"}:
            row.last_success_at = now


def deliver_outbox(limit=20):
    # Lease messages for five minutes before releasing the write transaction.
    deadline = time.monotonic() + 60
    for _ in range(limit):
        if time.monotonic() >= deadline:
            return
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
            member = not row.tenant_id or db.scalar(
                select(TenantMembership.id).where(
                    TenantMembership.tenant_id == row.tenant_id,
                    TenantMembership.user_id == row.user_id,
                    TenantMembership.active.is_(True),
                )
            )
            if (
                not user
                or not user.active
                or not member
                or not email_preference(db, row.tenant_id, row.template)
            ):
                row.state = "SKIPPED"
                db.add(
                    EmailDelivery(
                        outbox_id=row.id,
                        operation="WORKER",
                        outcome="SKIPPED",
                        error_code="RECIPIENT_UNAVAILABLE",
                    )
                )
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
            db.add(
                EmailDelivery(
                    outbox_id=row.id,
                    operation="WORKER",
                    outcome=result,
                    error_code="SMTP_UNAVAILABLE" if result == "FAILED" else None,
                )
            )


def run_cycle(force=False, *, manual=False):
    try:
        completed = process_jobs(force=force)
        deliver_outbox()
        deliver_customer_messages()
    except Exception:
        heartbeat("FAILED")
        raise
    heartbeat(("MANUAL" if manual else "DONE") if completed else "FAILED")


def healthy():
    with Session(engine()) as db:
        row = db.scalar(select(ScheduledJob).where(ScheduledJob.key == "worker"))
        if not row or row.last_outcome != "DONE" or row.last_run <= utcnow() - timedelta(minutes=2):
            return False
        return (
            db.scalar(
                select(ScheduledJob.id)
                .where(ScheduledJob.enabled.is_(True), ScheduledJob.last_outcome == "FAILED")
                .limit(1)
            )
            is None
        )


def main():
    parser = argparse.ArgumentParser(description="Procesamiento comercial de Raíz Beauty")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--health", action="store_true")
    args = parser.parse_args()
    if args.health:
        raise SystemExit(0 if healthy() else 1)
    if args.once:
        run_cycle(force=args.force, manual=True)
        return
    while True:
        try:
            run_cycle(force=args.force)
        except Exception as failure:
            operation_log("worker_failed", level=ERROR, error_type=type(failure).__name__)
        time.sleep(30)


if __name__ == "__main__":
    main()
