from datetime import UTC, timedelta
from decimal import Decimal
from hashlib import sha256
from json import dumps
from secrets import token_hex

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import or_, select, update

from app.database.base import utcnow
from app.modules.appointments import models as a
from app.modules.appointments.engine import ReservationEngine, conflict
from app.modules.appointments.schemas import Selection
from app.modules.audit.service import audit
from app.modules.communications.models import EmailOutbox
from app.modules.operations import models as m
from app.modules.operations.router import policy
from app.modules.operations.schemas import Booking, CustomerInput
from app.modules.operations.service import branch_ids, half_up
from app.shared.api import required

TRANSITIONS = {
    "confirm": ({"PENDING_CONFIRMATION", "PENDING_DEPOSIT"}, "CONFIRMED"),
    "check-in": ({"CONFIRMED"}, "CHECKED_IN"),
    "start": ({"CHECKED_IN"}, "IN_PROGRESS"),
    "complete": ({"IN_PROGRESS"}, "COMPLETED"),
    "cancel": ({"PENDING_CONFIRMATION", "PENDING_DEPOSIT", "CONFIRMED"}, "CANCELLED"),
    "no-show": ({"CONFIRMED"}, "NO_SHOW"),
}
MOVABLE = TRANSITIONS["cancel"][0]


def settings(db, tenant):
    row = policy(db, tenant, "booking")
    return Booking.model_validate(row.data if row else {})


def fingerprint(value):
    return sha256(dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def idempotent(db, tenant, scope, operation, key, body, execute):
    if not key or not 12 <= len(key) <= 100:
        raise HTTPException(422, "Indica una clave de idempotencia de 12 a 100 caracteres.")
    proof = fingerprint(body)
    row = db.scalar(
        select(a.BookingRequest).filter_by(
            tenant_id=tenant,
            scope=scope,
            operation=operation,
            key=key,
        )
    )
    if row:
        if row.fingerprint != proof:
            raise HTTPException(409, "La clave ya corresponde a otra solicitud.")
        return row.result
    result = jsonable_encoder(execute())
    db.add(
        a.BookingRequest(
            tenant_id=tenant,
            scope=scope,
            operation=operation,
            key=key,
            fingerprint=proof,
            result=result,
        )
    )
    db.commit()
    return result


def log_event(db, appointment, actor, request, kind, **details):
    from app.modules.appointments.messages import appointment_message
    from app.modules.appointments.realtime import signal

    signal(db, appointment.tenant_id, appointment.branch_id, "appointment." + kind)
    appointment_message(db, appointment, kind, details)
    if kind in {"rescheduled", "cancel", "expired", "no_show", "complete"}:
        db.execute(
            update(EmailOutbox)
            .where(
                EmailOutbox.tenant_id == appointment.tenant_id,
                EmailOutbox.state == "PENDING",
                EmailOutbox.dedup_key.startswith(
                    f"appointment_reminder:appointment:{appointment.id}:"
                ),
            )
            .values(state="SKIPPED")
        )
    db.add(
        a.BookingEvent(
            tenant_id=appointment.tenant_id,
            appointment_id=appointment.id,
            actor_id=actor,
            kind=kind,
            details=details,
        )
    )
    audit(
        db,
        request,
        "appointment." + kind,
        "appointments",
        actor=actor,
        tenant=appointment.tenant_id,
        branch=appointment.branch_id,
        record=appointment.id,
        details=details,
    )


def list_scope(db, ctx, *, own=False):
    statement = select(a.Appointment).where(
        a.Appointment.tenant_id == ctx.id, a.Appointment.branch_id.in_(branch_ids(ctx))
    )
    if own or "tenant.calendar.view_all" not in ctx.permissions:
        specialist = db.scalar(
            select(m.Employee.id).filter_by(tenant_id=ctx.id, membership_id=ctx.membership.id)
        )
        statement = (
            statement.where(
                a.Appointment.id.in_(
                    select(a.AppointmentService.appointment_id).where(
                        a.AppointmentService.specialist_id == specialist
                    )
                )
            )
            if specialist
            else statement.where(a.Appointment.id.is_(None))
        )
    return statement


def get_appointment(db, ctx, identifier):
    return required(db.scalar(list_scope(db, ctx).where(a.Appointment.id == str(identifier))))


def appointment_steps(db, identifier):
    return list(
        db.scalars(
            select(a.AppointmentService)
            .filter_by(appointment_id=identifier)
            .order_by(a.AppointmentService.position)
        )
    )


def appointment_view(db, row, *, private=True, specialist=None):
    fields = (
        "id",
        "code",
        "branch_id",
        "start",
        "end",
        "timezone",
        "status",
        "origin",
        "price_minor",
        "currency",
        "deposit_required",
        "deposit_received",
        "version",
        "expires_at",
        "package_id",
        "series_key",
    )
    output = {name: getattr(row, name) for name in fields}
    if not private or specialist:
        output.pop("origin")
        output.pop("package_id")
        output.pop("series_key")
    if specialist:
        for name in ("price_minor", "deposit_required", "deposit_received"):
            output.pop(name)
    if private:
        customer = db.get(m.Customer, row.customer_id)
        output["customer_name"] = (customer.name + " " + customer.data["family_name"]).strip()
        if not specialist:
            output.update(
                customer_id=row.customer_id, notes=row.notes, customer_notes=row.customer_notes
            )
    output["services"] = []
    for step in appointment_steps(db, row.id):
        if specialist and step.specialist_id != specialist:
            continue
        snapshot = step.snapshot.copy()
        if not private or specialist:
            for key in ("resources", "deposit_minor"):
                snapshot.pop(key, None)
        if specialist:
            for key in ("price_minor", "price_type", "addons"):
                snapshot.pop(key, None)
        output["services"].append(
            {
                **snapshot,
                "id": step.id,
                "start": step.start,
                "end": step.end,
                "status": step.status,
                "specialist_id": step.specialist_id,
                "actual_start": step.actual_start,
                "actual_end": step.actual_end,
            }
        )
    if not private:
        if any(item["price_type"] not in {"FIXED", "FROM"} for item in output["services"]):
            output["price_minor"] = None
        output["services"] = [
            {
                key: item[key]
                for key in (
                    "service_name",
                    "specialist_name",
                    "start",
                    "end",
                    "price_type",
                )
            }
            for item in output["services"]
        ]
    return output


def create_customer(db, tenant, branch, contact, origin):
    values = CustomerInput(
        code="C-" + token_hex(6).upper(), branch_id=branch, origin=origin, **contact.model_dump()
    )
    row = m.Customer(
        tenant_id=tenant,
        code=values.code,
        name=values.name,
        data=values.model_dump(mode="json", exclude={"name", "code", "state"}),
    )
    db.add(row)
    db.flush()
    return row


def allocate(db, tenant, branch, step, *, appointment=None, hold=None, step_id=None):
    for target in [{"specialist_id": step["specialist_id"]}, *step["resources"]]:
        db.add(
            a.Allocation(
                tenant_id=tenant,
                branch_id=branch,
                appointment_id=appointment,
                hold_id=hold,
                step_id=step_id,
                start=step["start"],
                end=step["end"],
                **target,
            )
        )


def release(db, statement):
    db.execute(
        update(a.Allocation)
        .where(statement, a.Allocation.released.is_(False))
        .values(released=True)
    )


def exact_plan(db, tenant, branch, selection, **options):
    start = selection.start.astimezone(UTC)
    engine = ReservationEngine(db, tenant, branch, selection, start + timedelta(days=1), **options)
    plan = engine.at(start)
    if plan is None:
        raise conflict()
    return plan


def check_customer_interval(db, tenant, customer, plan, *, except_id=None):
    query = select(a.Appointment.id).where(
        a.Appointment.tenant_id == tenant,
        a.Appointment.customer_id == customer,
        a.Appointment.start < plan["end"],
        a.Appointment.end > plan["start"],
        a.Appointment.status.not_in(["CANCELLED", "NO_SHOW"]),
        or_(a.Appointment.expires_at.is_(None), a.Appointment.expires_at > utcnow()),
    )
    if except_id:
        query = query.where(a.Appointment.id != except_id)
    if db.scalar(query.limit(1)):
        raise HTTPException(409, "El cliente ya tiene una cita durante este intervalo.")


def persist_appointment(
    db,
    tenant,
    branch,
    selection,
    plan,
    customer,
    request,
    *,
    actor=None,
    origin="INTERNAL",
    pending=False,
    notes="",
    booking=None,
):
    check_customer_interval(db, tenant.id, customer.id, plan)
    deposit = plan["deposit_minor"]
    if booking and booking.deposit_required:
        if booking.deposit_mode == "FIXED":
            deposit = booking.deposit_amount
        if booking.deposit_mode == "PERCENT":
            deposit = half_up(Decimal(plan["price_minor"] * booking.deposit_amount) / 10000)
    elif origin == "PUBLIC":
        deposit = 0
    deposit = min(deposit, plan["price_minor"])
    status = "PENDING_DEPOSIT" if deposit else "PENDING_CONFIRMATION" if pending else "CONFIRMED"
    if origin == "WALK_IN" and not deposit:
        status = "CHECKED_IN"
    expiry = None
    if origin == "PUBLIC" and status != "CONFIRMED":
        expiry = min(
            plan["start"], utcnow() + timedelta(minutes=max(1, booking.confirmation_minutes))
        )
    row = a.Appointment(
        tenant_id=tenant.id,
        branch_id=branch.id,
        code=token_hex(8).upper(),
        customer_id=customer.id,
        actor_id=actor,
        start=plan["start"],
        end=plan["end"],
        timezone=branch.timezone,
        status=status,
        origin=origin,
        currency=tenant.currency,
        price_minor=plan["price_minor"],
        deposit_required=deposit,
        expires_at=expiry,
        notes=notes if actor else "",
        customer_notes=notes if not actor else "",
        package_id=str(selection.package_id) if selection.package_id else None,
    )
    db.add(row)
    db.flush()
    for index, step in enumerate(plan["steps"]):
        item = a.AppointmentService(
            appointment_id=row.id,
            position=index,
            service_id=step["service_id"],
            specialist_id=step["specialist_id"],
            start=step["start"],
            end=step["end"],
            snapshot={
                key: value
                for key, value in step.items()
                if key not in {"start", "end", "specialist_id"}
            },
        )
        db.add(item)
        db.flush()
        allocate(db, tenant.id, branch.id, step, appointment=row.id, step_id=item.id)
    log_event(db, row, actor, request, "created", status=status)
    db.flush()
    return row


def check_version(row, version):
    if row.version != version:
        raise HTTPException(409, "La cita cambió. Actualiza la agenda e intenta de nuevo.")


def transition(db, row, action, body, actor, request):
    check_version(row, body.version)
    allowed, target = TRANSITIONS[action]
    if row.status not in allowed:
        raise HTTPException(409, "El estado actual no permite esta acción.")
    if action == "no-show" and utcnow() < row.start + timedelta(
        minutes=settings(db, row.tenant_id).tolerance_minutes
    ):
        raise HTTPException(409, "Todavía no vence el tiempo de tolerancia.")
    if action == "confirm" and (
        row.deposit_received < row.deposit_required
        or (row.expires_at and row.expires_at <= utcnow())
    ):
        raise HTTPException(409, "Revisa el anticipo y la vigencia antes de confirmar.")
    if action == "cancel" and not body.reason.strip():
        raise HTTPException(422, "Indica el motivo de cancelación.")
    if action == "complete":
        steps = appointment_steps(db, row.id)
        if any(step.status not in {"COMPLETED", "CANCELLED"} for step in steps):
            raise HTTPException(409, "Completa o cancela los servicios pendientes.")
    previous = row.status
    row.status = target
    row.version += 1
    row.expires_at = None
    if target in {"CANCELLED", "NO_SHOW"}:
        release(db, a.Allocation.appointment_id == row.id)
    if target == "CANCELLED":
        row.cancelled_at, row.cancellation_reason = utcnow(), body.reason
        db.execute(
            update(a.Deposit)
            .filter_by(appointment_id=row.id, status="CONFIRMED")
            .values(status="REFUND_REQUIRED")
        )
    handoff = {}
    if action == "complete":
        handoff = {
            "currency": row.currency,
            "customer_id": row.customer_id,
            "branch_id": row.branch_id,
            "items": [
                {
                    "step_id": step.id,
                    "status": step.status,
                    "specialist_id": step.performed_by,
                    "price_minor": step.snapshot["price_minor"],
                    "duration": step.snapshot["duration"],
                    "variant_code": step.snapshot["variant_code"],
                    "addons": step.snapshot["addons"],
                }
                for step in steps
                if step.status == "COMPLETED"
            ],
            "excluded_step_ids": [step.id for step in steps if step.status == "CANCELLED"],
            "deposits": [
                {"id": deposit.id, "amount_minor": deposit.amount_minor}
                for deposit in db.scalars(
                    select(a.Deposit).filter_by(appointment_id=row.id, status="CONFIRMED")
                )
            ],
        }
    log_event(
        db,
        row,
        actor,
        request,
        action.replace("-", "_"),
        before=previous,
        after=target,
        reason_recorded=bool(body.reason),
        **handoff,
    )
    if action == "complete":
        from app.modules.commercial.service import enforce_operation
        from app.modules.pos.service import from_appointment

        try:
            enforce_operation(db, row.tenant_id, "tenant.sales.create")
        except HTTPException as error:
            if error.status_code != 403:
                raise
        else:
            from_appointment(db, row, actor)


def reschedule(db, row, branch, body, actor, request, *, public=False):
    check_version(row, body.version)
    if row.status not in MOVABLE or (row.expires_at and row.expires_at <= utcnow()):
        raise HTTPException(409, "La cita no se puede reprogramar.")
    old_steps = appointment_steps(db, row.id)
    if body.duration_minutes is not None:
        target = next(
            (index for index, step in enumerate(old_steps) if step.id == str(body.step_id)), None
        )
        if target is None and (len(old_steps) != 1 or body.step_id):
            raise HTTPException(422, "Selecciona el servicio cuya duración quieres modificar.")
        target = target or 0
    historical = [
        tuple(item.snapshot[key] for key in ("duration", "preparation", "cleanup"))
        for item in old_steps
    ]
    if body.duration_minutes is not None:
        historical[target] = (body.duration_minutes, *historical[target][1:])
    selection = Selection(
        branch_id=branch.id,
        start=body.start,
        package_id=row.package_id,
        services=[
            {
                "service_id": item.service_id,
                "variant_code": item.snapshot["variant_code"],
                "offset_minutes": item.snapshot.get("offset_minutes"),
                "specialist_id": body.specialist_id or item.specialist_id,
                "addons": [
                    {"id": addon["id"], "quantity": addon["quantity"]}
                    for addon in item.snapshot["addons"]
                ],
            }
            for item in old_steps
        ],
    )
    plan = exact_plan(
        db,
        row.tenant_id,
        branch,
        selection,
        appointment=row.id,
        public=public,
        historical_minutes=historical,
    )
    if [item.service_id for item in old_steps] != [item["service_id"] for item in plan["steps"]]:
        raise HTTPException(409, "La composición del paquete ha cambiado.")
    check_customer_interval(db, row.tenant_id, row.customer_id, plan, except_id=row.id)
    before = {
        "start": row.start.isoformat(),
        "end": row.end.isoformat(),
        "steps": [
            {
                "specialist": item.specialist_id,
                "resources": item.snapshot["resources"],
                "duration": item.snapshot["duration"],
            }
            for item in old_steps
        ],
    }
    release(db, a.Allocation.appointment_id == row.id)
    for item, step in zip(old_steps, plan["steps"], strict=True):
        item.specialist_id, item.start, item.end = step["specialist_id"], step["start"], step["end"]
        item.snapshot = {
            **item.snapshot,
            **{
                key: step[key]
                for key in (
                    "specialist_name",
                    "duration",
                    "preparation",
                    "cleanup",
                    "resources",
                )
            },
        }
        allocate(db, row.tenant_id, row.branch_id, step, appointment=row.id, step_id=item.id)
    row.start, row.end = plan["start"], plan["end"]
    row.version += 1
    log_event(
        db,
        row,
        actor,
        request,
        "rescheduled",
        before=before,
        after={
            "start": row.start.isoformat(),
            "end": row.end.isoformat(),
            "steps": [
                {
                    "specialist": step["specialist_id"],
                    "resources": step["resources"],
                    "duration": step["duration"],
                }
                for step in plan["steps"]
            ],
        },
        reason_recorded=bool(body.reason),
    )


def require_versioned_write(db):
    if not db.get_bind().get_execution_options().get("write"):
        raise RuntimeError("Las ocupaciones requieren una transacción de escritura.")
