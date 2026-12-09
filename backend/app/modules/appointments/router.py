from collections import Counter
from datetime import UTC, date, timedelta
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Header, HTTPException, Query, Request
from pydantic import AwareDatetime
from sqlalchemy import select

from app.database.base import utcnow
from app.dependencies.access import DB
from app.modules.appointments import models as a
from app.modules.appointments import schemas as s
from app.modules.appointments.engine import ReservationEngine
from app.modules.appointments.service import (
    MOVABLE,
    appointment_steps,
    appointment_view,
    check_version,
    create_customer,
    exact_plan,
    get_appointment,
    idempotent,
    list_scope,
    log_event,
    persist_appointment,
    release,
    require_versioned_write,
    reschedule,
    settings,
    transition,
)
from app.modules.commercial.service import enforce_operation
from app.modules.operations import models as m
from app.modules.operations.appointments_prep import opening_windows, worker_windows
from app.modules.operations.service import authorize, get_branch, offer_for, record, require
from app.shared.api import required
from app.shared.files import download_file, store_file

router = APIRouter(prefix="/tenant", tags=["Agenda y citas"])
Idempotency = Annotated[str, Header(alias="Idempotency-Key", min_length=12, max_length=100)]
Action = Literal["confirm", "check-in", "start", "complete", "cancel", "no-show"]


def user_id(ctx):
    return ctx.identity.user.id


def own_worker(db, ctx):
    return db.scalar(
        select(m.Employee.id).filter_by(tenant_id=ctx.id, membership_id=ctx.membership.id)
    )


def display(db, ctx, row):
    if "tenant.calendar.view_all" in ctx.permissions:
        return appointment_view(db, row)
    return appointment_view(db, row, specialist=required(own_worker(db, ctx)))


@router.get("/appointments")
@router.get("/calendar")
def calendar(
    db: DB,
    start: AwareDatetime,
    end: AwareDatetime,
    branch_id: UUID | None = None,
    customer_id: UUID | None = None,
    specialist_id: UUID | None = None,
    resource_id: UUID | None = None,
    status: str | None = None,
    counts: bool = False,
    page: int = Query(1, ge=1),
    size: int = Query(100, ge=1, le=100),
    ctx=authorize("appointments.view"),
):
    if end <= start or end - start > timedelta(days=93):
        raise HTTPException(422, "Selecciona un período de hasta 93 días.")
    statement = list_scope(db, ctx).where(a.Appointment.start < end, a.Appointment.end > start)
    if branch_id:
        statement = statement.where(a.Appointment.branch_id == get_branch(db, ctx, branch_id).id)
    if status:
        statement = statement.where(a.Appointment.status == status)
    if customer_id:
        require(db, ctx, "customers.view")
        statement = statement.where(a.Appointment.customer_id == str(customer_id))
    if specialist_id:
        require(db, ctx, "calendar.view_all")
        statement = statement.where(
            a.Appointment.id.in_(
                select(a.AppointmentService.appointment_id).where(
                    a.AppointmentService.specialist_id == str(specialist_id)
                )
            )
        )
    if resource_id:
        require(db, ctx, "calendar.view_all")
        statement = statement.where(
            a.Appointment.id.in_(
                select(a.Allocation.appointment_id).where(
                    a.Allocation.resource_id == str(resource_id), a.Allocation.released.is_(False)
                )
            )
        )
    rows = list(
        db.scalars(
            statement.order_by(a.Appointment.start, a.Appointment.id)
            .offset((page - 1) * size)
            .limit(size + 1)
        )
    )
    result = {"items": [display(db, ctx, row) for row in rows[:size]], "has_more": len(rows) > size}
    if counts:
        zone = ZoneInfo(
            get_branch(db, ctx, branch_id).timezone if branch_id else ctx.tenant.timezone
        )
        result["counts"] = dict(
            Counter(
                instant.astimezone(zone).date().isoformat()
                for instant in db.scalars(statement.with_only_columns(a.Appointment.start))
            )
        )
    return result


@router.get("/calendar/specialists")
def calendar_specialists(
    branch_id: UUID,
    day: date,
    db: DB,
    specialist_id: UUID | None = None,
    page: int = Query(1, ge=1),
    ctx=authorize("appointments.view"),
):
    branch = get_branch(db, ctx, branch_id)
    query = (
        ctx.query(m.Employee)
        .where(m.Employee.state == "ACTIVE")
        .order_by(m.Employee.name, m.Employee.id)
    )
    if "tenant.calendar.view_all" not in ctx.permissions:
        query = query.where(m.Employee.membership_id == ctx.membership.id)
    if specialist_id:
        query = query.where(m.Employee.id == str(specialist_id))
    workers = [
        row
        for row in db.scalars(query)
        if row.data["specialist"] and branch.id in row.data["branches"]
    ]
    opens = opening_windows(db, ctx.id, branch, day)
    start, finish = (page - 1) * 25, page * 25
    return {
        "items": [
            {
                "id": row.id,
                "name": row.data["professional_name"] or row.name,
                "specialties": row.data.get("specialties", []),
                "windows": worker_windows(row, branch, day, opens),
            }
            for row in workers[start:finish]
        ],
        "has_more": len(workers) > finish,
    }


@router.get("/calendar/resources")
def calendar_resources(branch_id: UUID, db: DB, ctx=authorize("calendar.view_all")):
    branch = get_branch(db, ctx, branch_id)
    return [
        {
            "id": row.id,
            "name": row.name,
            "capacity": row.data["capacity"],
            "status": row.data["operational_status"],
        }
        for row in db.scalars(
            ctx.query(m.Resource)
            .where(m.Resource.branch_id == branch.id, m.Resource.state == "ACTIVE")
            .order_by(m.Resource.name)
        )
    ]


@router.get("/calendar/my-agenda")
def my_agenda(db: DB, start: AwareDatetime, end: AwareDatetime, ctx=authorize("calendar.view_own")):
    if end <= start or end - start > timedelta(days=31):
        raise HTTPException(422, "Selecciona un período de hasta 31 días.")
    worker = required(own_worker(db, ctx))
    rows = db.scalars(
        list_scope(db, ctx, own=True)
        .where(
            a.Appointment.start < end,
            a.Appointment.end > start,
        )
        .order_by(a.Appointment.start, a.Appointment.id)
    )
    return {"items": [appointment_view(db, row, specialist=worker) for row in rows]}


@router.get("/calendar/options/{kind}")
def options(
    kind: Literal["services", "specialists", "customers", "resources", "packages"],
    branch_id: UUID,
    db: DB,
    q: str = Query("", max_length=100),
    page: int = Query(1, ge=1),
    ctx=authorize("calendar.view_all"),
):
    branch = get_branch(db, ctx, branch_id)
    models = {
        "services": m.Service,
        "specialists": m.Employee,
        "customers": m.Customer,
        "resources": m.Resource,
        "packages": m.Package,
    }
    model = models[kind]
    permission = {
        "customers": "tenant.customers.view",
        "services": "tenant.services.view",
        "packages": "tenant.services.view",
        "specialists": "tenant.specialists.view",
    }.get(kind)
    if permission:
        enforce_operation(db, ctx.id, permission)
        if kind in {"customers", "services", "packages"} and permission not in ctx.permissions:
            raise HTTPException(403, "No tienes permiso para consultar estas opciones.")
    term = q.strip().casefold()
    digits = "".join(value for value in term if value.isdigit())
    results = []
    for row in db.scalars(
        ctx.query(model).where(model.state == "ACTIVE").order_by(model.name, model.id)
    ):
        data = row.data
        name = row.name
        extra = {}
        searchable = [name, getattr(row, "code", "")]
        if kind == "customers":
            if data["branch_id"] not in {branch.id, None} or (
                data["branch_id"] is None and not ctx.membership.all_branches
            ):
                continue
            name = f"{row.name} {data['family_name']}".strip()
            searchable.extend([name, data["email"] or ""])
            if (
                digits
                and all(char.isdigit() or char in "-+(). " for char in term)
                and digits in data["phone"]
            ):
                searchable.append(term)
        elif kind == "specialists":
            if not data["specialist"] or branch.id not in data["branches"]:
                continue
            name = data["professional_name"] or name
            searchable.append(name)
        elif kind == "resources" and row.branch_id != branch.id:
            continue
        elif kind == "packages" and data["branches"] and branch.id not in data["branches"]:
            continue
        elif kind == "services":
            if offer_for(row, branch.id) is None:
                continue
            extra["variants"] = [
                {"code": item["code"], "name": item["name"]}
                for item in data["variants"]
                if item["state"] == "ACTIVE"
            ]
            extra["addons"] = [
                {"id": addon.id, "name": addon.name, "max_quantity": addon.data["max_quantity"]}
                for addon in db.scalars(
                    ctx.query(m.Addon)
                    .where(m.Addon.id.in_(data["addon_ids"]), m.Addon.state == "ACTIVE")
                    .order_by(m.Addon.name)
                )
            ]
        if not term or any(term in item.casefold() for item in searchable):
            results.append({"id": row.id, "name": name, **extra})
        if len(results) > page * 25:
            break
    return {"items": results[(page - 1) * 25 : page * 25], "has_more": len(results) > page * 25}


def availability(db, tenant, branch, body, rules, *, public=False):
    if not body.start < body.end <= body.start + timedelta(days=2):
        raise HTTPException(422, "Selecciona un intervalo de hasta 48 horas.")
    engine = ReservationEngine(db, tenant, branch, body, body.end, public=public)
    current = max(
        body.start.astimezone(UTC), utcnow() + timedelta(hours=rules.minimum_hours if public else 0)
    )
    current = current.replace(second=0, microsecond=0) + (
        timedelta(minutes=1) if current.second or current.microsecond else timedelta()
    )
    maximum = min(body.end, utcnow() + timedelta(days=rules.maximum_days)) if public else body.end
    result = []
    while current < maximum and len(result) < 40:
        local = current.astimezone(ZoneInfo(branch.timezone))
        if (local.hour * 60 + local.minute) % rules.interval == 0:
            plan = engine.at(current)
            if plan:
                result.append(plan)
        current += timedelta(minutes=1)
    return result


@router.post("/availability/search")
@router.post("/availability/packages")
def search(body: s.Search, db: DB, ctx=authorize("appointments.create")):
    branch = get_branch(db, ctx, body.branch_id)
    return {"items": availability(db, ctx.id, branch, body, settings(db, ctx.id))}


@router.post("/availability/validate")
def validate(body: s.Selection, db: DB, ctx=authorize("appointments.create")):
    branch = get_branch(db, ctx, body.branch_id)
    return exact_plan(db, ctx.id, branch, body)


@router.post("/appointments", status_code=201)
def create(
    body: s.Create, db: DB, request: Request, key: Idempotency, ctx=authorize("appointments.create")
):
    require_versioned_write(db)
    branch = get_branch(db, ctx, body.branch_id)
    for feature in ("customers", "services", "specialists"):
        enforce_operation(db, ctx.id, f"tenant.{feature}.view")

    def execute():
        now = utcnow()
        if body.start < now - timedelta(minutes=2) or (
            body.origin == "WALK_IN" and body.start > now + timedelta(minutes=5)
        ):
            raise HTTPException(422, "La hora de la cita no es válida.")
        plan = exact_plan(db, ctx.id, branch, body)
        if body.customer:
            require(db, ctx, "customers.create")
            customer = create_customer(db, ctx.id, branch.id, body.customer, body.origin)
        else:
            require(db, ctx, "customers.view")
            customer = record(db, ctx.id, m.Customer, body.customer_id, ctx, active=True)
            if customer.data["branch_id"] not in {None, branch.id}:
                raise HTTPException(404, "Cliente no disponible para esta sucursal.")
        row = persist_appointment(
            db,
            ctx.tenant,
            branch,
            body,
            plan,
            customer,
            request,
            actor=user_id(ctx),
            origin=body.origin,
            pending=body.pending,
            notes=body.notes,
            booking=settings(db, ctx.id),
        )
        return {"id": row.id, "code": row.code, "status": row.status, "version": row.version}

    return idempotent(
        db, ctx.id, user_id(ctx), "create", key, body.model_dump(mode="json"), execute
    )


@router.get("/appointments/{identifier}")
def detail(identifier: UUID, db: DB, ctx=authorize("appointments.view")):
    return display(db, ctx, get_appointment(db, ctx, identifier))


@router.get("/customers/{identifier}/appointments")
def customer_appointments(
    identifier: UUID, db: DB, page: int = Query(1, ge=1), ctx=authorize("appointments.view")
):
    require(db, ctx, "customers.view")
    customer = record(db, ctx.id, m.Customer, identifier, ctx)
    rows = list(
        db.scalars(
            list_scope(db, ctx)
            .where(a.Appointment.customer_id == customer.id)
            .order_by(a.Appointment.start.desc(), a.Appointment.id.desc())
            .offset((page - 1) * 25)
            .limit(26)
        )
    )
    return {"items": [display(db, ctx, row) for row in rows[:25]], "has_more": len(rows) > 25}


@router.get("/appointments/{identifier}/history")
def history(identifier: UUID, db: DB, ctx=authorize("appointments.history.view")):
    row = get_appointment(db, ctx, identifier)
    full = "tenant.calendar.view_all" in ctx.permissions
    return [
        {"kind": event.kind, "at": event.created_at, "details": event.details if full else {}}
        for event in db.scalars(
            select(a.BookingEvent)
            .filter_by(appointment_id=row.id)
            .order_by(a.BookingEvent.created_at, a.BookingEvent.id)
        )
    ]


@router.get("/appointments/{identifier}/communications")
def communications(identifier: UUID, db: DB, ctx=authorize("appointments.communications.view")):
    row = get_appointment(db, ctx, identifier)
    return [
        {
            "id": item.id,
            "kind": item.kind,
            "channel": "SMTP",
            "status": item.status,
            "scheduled_at": item.created_at,
            "processed_at": item.processed_at,
            "attempts": item.attempts,
            "error_code": item.error_code,
        }
        for item in db.scalars(
            select(a.CustomerMessage)
            .filter_by(appointment_id=row.id)
            .order_by(a.CustomerMessage.created_at.desc())
            .limit(100)
        )
    ]


@router.post("/appointments/{identifier}/communications/{message_id}/resend", status_code=202)
def resend(
    identifier: UUID,
    message_id: UUID,
    db: DB,
    request: Request,
    ctx=authorize("appointments.communications.resend"),
):
    from app.modules.appointments.messages import queue

    row = get_appointment(db, ctx, identifier)
    item = required(
        db.scalar(
            select(a.CustomerMessage).filter_by(
                id=str(message_id), appointment_id=row.id, tenant_id=ctx.id
            )
        )
    )
    if item.status not in {"SENT", "FAILED"} or item.kind == "appointment_reminder":
        raise HTTPException(409, "Este mensaje no puede reenviarse.")
    if row.status in {"CANCELLED", "NO_SHOW"} and item.kind != "appointment_cancelled":
        raise HTTPException(409, "La comunicación ya no corresponde al estado de la cita.")
    key = item.key.split(":resend:", 1)[0] + ":resend:" + utcnow().date().isoformat()
    if db.scalar(select(a.CustomerMessage.id).filter_by(key=key)):
        raise HTTPException(429, "Esta comunicación ya se reenvió hoy.")
    queue(db, row.tenant_id, row.branch_id, row.customer_id, item.kind, key, appointment=row)
    db.flush()
    if not db.scalar(select(a.CustomerMessage.id).filter_by(key=key)):
        raise HTTPException(409, "No hay un correo autorizado para la cita.")
    log_event(db, row, user_id(ctx), request, "communication_resent", message_id=item.id)
    db.commit()
    return {"status": "PENDING"}


@router.patch("/appointments/{identifier}")
def edit(
    identifier: UUID, body: s.Edit, db: DB, request: Request, ctx=authorize("appointments.update")
):
    row = get_appointment(db, ctx, identifier)
    check_version(row, body.version)
    row.notes = body.notes
    row.version += 1
    log_event(db, row, user_id(ctx), request, "updated")
    db.commit()
    return display(db, ctx, row)


@router.post("/appointments/{identifier}/reschedule")
def move(
    identifier: UUID,
    body: s.Reschedule,
    db: DB,
    request: Request,
    preview: bool = False,
    ctx=authorize("appointments.reschedule"),
):
    if body.duration_minutes is not None:
        require(db, ctx, "appointments.update")
    row = get_appointment(db, ctx, identifier)
    branch = get_branch(db, ctx, row.branch_id)
    if body.start < utcnow():
        raise HTTPException(422, "Selecciona un horario futuro.")
    reschedule(db, row, branch, body, user_id(ctx), request)
    if preview:
        result = display(db, ctx, row)
        db.rollback()
        return result
    db.commit()
    return display(db, ctx, row)


@router.post("/appointments/{identifier}/steps/{step_id}")
def step_status(
    identifier: UUID,
    step_id: UUID,
    body: s.StepUpdate,
    db: DB,
    request: Request,
    ctx=authorize("appointments.view"),
):
    row = get_appointment(db, ctx, identifier)
    step = required(
        next((step for step in appointment_steps(db, row.id) if step.id == str(step_id)), None)
    )
    if "tenant.calendar.view_all" not in ctx.permissions and step.specialist_id != own_worker(
        db, ctx
    ):
        raise HTTPException(404, "Servicio no disponible.")
    check_version(row, body.version)
    target = body.status
    require(
        db,
        ctx,
        "appointments."
        + {
            "WAITING": "start",
            "IN_PROGRESS": "start",
            "COMPLETED": "complete",
            "CANCELLED": "cancel",
        }[target],
    )
    allowed = {
        "WAITING": {"PENDING"},
        "IN_PROGRESS": {"PENDING", "WAITING"},
        "COMPLETED": {"IN_PROGRESS"},
        "CANCELLED": {"PENDING", "WAITING"},
    }
    if row.status not in {"CHECKED_IN", "IN_PROGRESS"} or step.status not in allowed[target]:
        raise HTTPException(409, "El servicio no admite la transición solicitada.")
    if target == "IN_PROGRESS":
        step.actual_start, step.performed_by = utcnow(), step.specialist_id
        row.status = "IN_PROGRESS"
    elif target == "COMPLETED":
        step.actual_end = utcnow()
    elif target == "CANCELLED":
        if not body.reason.strip():
            raise HTTPException(422, "Indica el motivo de cancelación.")
        release(db, a.Allocation.step_id == step.id)
    previous, step.status = step.status, target
    if target == "COMPLETED":
        from app.modules.inventory.fulfillment import appointment_completed

        appointment_completed(db, ctx, request, row, step)
    row.version += 1
    log_event(
        db,
        row,
        user_id(ctx),
        request,
        "service_state",
        step=step.id,
        before=previous,
        after=target,
        reason_recorded=bool(body.reason),
    )
    db.commit()
    return display(db, ctx, row)


@router.get("/appointments/{identifier}/deposits")
def deposits(identifier: UUID, db: DB, ctx=authorize("appointments.deposits.view")):
    row = get_appointment(db, ctx, identifier)
    return list(
        db.scalars(
            select(a.Deposit).filter_by(appointment_id=row.id).order_by(a.Deposit.created_at)
        )
    )


@router.get("/deposits/{identifier}/attachment")
def deposit_file(identifier: UUID, db: DB, ctx=authorize("appointments.deposits.view")):
    deposit = required(db.scalar(select(a.Deposit).filter_by(id=str(identifier), tenant_id=ctx.id)))
    get_appointment(db, ctx, deposit.appointment_id)
    return download_file(db, ctx.id, required(deposit.file_id))


@router.post("/appointments/{identifier}/deposits", status_code=201)
def add_deposit(
    identifier: UUID,
    body: s.DepositInput,
    db: DB,
    request: Request,
    key: Annotated[
        str | None, Header(alias="Idempotency-Key", min_length=12, max_length=100)
    ] = None,
    ctx=authorize("appointments.deposits.create"),
):
    row = get_appointment(db, ctx, identifier)
    if key:
        return idempotent(
            db,
            ctx.id,
            user_id(ctx),
            "deposit",
            key,
            {"appointment": row.id, **body.model_dump(mode="json")},
            lambda: store_deposit(db, ctx, row, body, request),
        )
    result = store_deposit(db, ctx, row, body, request)
    db.commit()
    return result


def store_deposit(db, ctx, row, body, request):
    check_version(row, body.version)
    if row.status not in MOVABLE or body.amount_minor > row.price_minor - row.deposit_received:
        raise HTTPException(409, "El monto o estado de la cita no permite registrar el anticipo.")
    deposit = a.Deposit(
        tenant_id=ctx.id,
        appointment_id=row.id,
        actor_id=user_id(ctx),
        amount_minor=body.amount_minor,
        method=body.method,
        notes=body.notes,
        file_id=store_file(db, ctx.id, body.attachment, "deposits") if body.attachment else None,
    )
    db.add(deposit)
    db.flush()
    row.version += 1
    log_event(
        db,
        row,
        user_id(ctx),
        request,
        "deposit_recorded",
        deposit=deposit.id,
        amount_minor=deposit.amount_minor,
    )
    return deposit


@router.post("/deposits/{identifier}/{action}")
def review_deposit(
    identifier: UUID,
    action: Literal["confirm", "reject"],
    body: s.Version,
    db: DB,
    request: Request,
    ctx=authorize("appointments.deposits.view"),
):
    require(db, ctx, "appointments.deposits." + action)
    deposit = required(db.scalar(select(a.Deposit).filter_by(id=str(identifier), tenant_id=ctx.id)))
    row = get_appointment(db, ctx, deposit.appointment_id)
    check_version(row, body.version)
    if deposit.status != "UNDER_REVIEW" or row.status not in MOVABLE:
        raise HTTPException(409, "El anticipo no está pendiente de revisión.")
    if action == "confirm":
        if deposit.amount_minor + row.deposit_received > row.price_minor:
            raise HTTPException(409, "El saldo no admite el monto indicado.")
        row.deposit_received += deposit.amount_minor
    deposit.status = "CONFIRMED" if action == "confirm" else "REJECTED"
    row.version += 1
    log_event(
        db,
        row,
        user_id(ctx),
        request,
        "deposit_reviewed",
        deposit=deposit.id,
        status=deposit.status,
    )
    db.commit()
    return deposit


@router.post("/deposits/{identifier}/refund")
def record_refund(
    identifier: UUID,
    body: s.Version,
    db: DB,
    request: Request,
    ctx=authorize("appointments.deposits.confirm"),
):
    deposit = required(db.scalar(select(a.Deposit).filter_by(id=str(identifier), tenant_id=ctx.id)))
    row = get_appointment(db, ctx, deposit.appointment_id)
    check_version(row, body.version)
    if deposit.status != "REFUND_REQUIRED" or not body.reason.strip():
        raise HTTPException(
            409, "Verifica que la devolución esté pendiente e indica su referencia."
        )
    deposit.status = "REFUNDED"
    row.deposit_received -= deposit.amount_minor
    row.version += 1
    log_event(
        db,
        row,
        user_id(ctx),
        request,
        "deposit_refund_recorded",
        deposit=deposit.id,
        amount_minor=deposit.amount_minor,
    )
    db.commit()
    return deposit


@router.post("/appointments/{identifier}/{action}")
def change_status(
    identifier: UUID,
    action: Action,
    body: s.Version,
    db: DB,
    request: Request,
    ctx=authorize("appointments.view"),
):
    require(db, ctx, "appointments." + action.replace("-", "_"))
    row = get_appointment(db, ctx, identifier)
    if "tenant.calendar.view_all" not in ctx.permissions:
        raise HTTPException(403, "Usa las acciones de tus servicios asignados.")
    transition(db, row, action, body, user_id(ctx), request)
    db.commit()
    return display(db, ctx, row)
