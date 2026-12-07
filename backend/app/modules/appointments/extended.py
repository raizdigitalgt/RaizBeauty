from calendar import monthrange
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Query, Request
from pydantic import AwareDatetime
from sqlalchemy import select

from app.database.base import utcnow
from app.dependencies.access import DB
from app.modules.appointments import models as a
from app.modules.appointments import schemas as s
from app.modules.appointments.engine import active_allocations
from app.modules.appointments.messages import queue
from app.modules.appointments.realtime import signal
from app.modules.appointments.router import Idempotency, router, user_id
from app.modules.appointments.service import (
    allocate,
    appointment_steps,
    create_customer,
    exact_plan,
    get_appointment,
    idempotent,
    list_scope,
    log_event,
    persist_appointment,
    release,
    reschedule,
    settings,
    transition,
)
from app.modules.audit.service import audit
from app.modules.operations import models as m
from app.modules.operations.appointments_prep import (
    opening_windows,
    station_windows,
    union,
    worker_windows,
)
from app.modules.operations.service import authorize, branch_ids, get_branch, record, require
from app.shared.api import required
from app.shared.documents import csv_export, pdf, xlsx_export


def validate_waiting(db, ctx, body):
    branch = get_branch(db, ctx, body.branch_id)
    require(db, ctx, "customers.view")
    customer = record(db, ctx.id, m.Customer, body.customer_id, ctx, active=True)
    if customer.data["branch_id"] not in {None, branch.id}:
        raise HTTPException(404, "Cliente no disponible para esta sucursal.")
    if not utcnow() < body.start < body.end <= utcnow() + timedelta(days=365):
        raise HTTPException(422, "Selecciona un período futuro de hasta un año.")
    return branch, customer


def waiting_row(db, ctx, identifier):
    return required(
        db.scalar(
            ctx.query(a.WaitlistEntry).where(
                a.WaitlistEntry.id == str(identifier),
                a.WaitlistEntry.branch_id.in_(branch_ids(ctx)),
            )
        )
    )


def waiting_view(db, row):
    customer = db.get(m.Customer, row.customer_id)
    status = row.status
    if status in {"WAITING", "OFFERED"} and row.expires_at <= utcnow():
        status = "EXPIRED"
    return {
        "id": row.id,
        "status": status,
        "expires_at": row.expires_at,
        "selection": row.selection,
        "customer_name": (customer.name + " " + customer.data["family_name"]).strip(),
        "appointment_id": row.appointment_id,
    }


def waiting_event(db, ctx, request, row, action):
    signal(db, ctx.id, row.branch_id, "waitlist.updated")
    audit(
        db,
        request,
        "waitlist." + action,
        "waitlist_entries",
        tenant=ctx.id,
        branch=row.branch_id,
        actor=user_id(ctx),
        record=row.id,
    )


@router.get("/waitlist")
def waiting(db: DB, branch_id: UUID, page: int = Query(1, ge=1), ctx=authorize("waitlist.view")):
    branch = get_branch(db, ctx, branch_id)
    rows = db.scalars(
        ctx.query(a.WaitlistEntry)
        .where(a.WaitlistEntry.branch_id == branch.id)
        .order_by(a.WaitlistEntry.created_at.desc())
        .offset((page - 1) * 50)
        .limit(51)
    )
    entries = list(rows)
    return {"items": [waiting_view(db, row) for row in entries[:50]], "has_more": len(entries) > 50}


@router.post("/waitlist", status_code=201)
def add_waiting(body: s.WaitlistInput, db: DB, request: Request, ctx=authorize("waitlist.manage")):
    branch, customer = validate_waiting(db, ctx, body)
    row = a.WaitlistEntry(
        tenant_id=ctx.id,
        branch_id=branch.id,
        customer_id=customer.id,
        selection=body.model_dump(mode="json"),
        expires_at=body.end,
    )
    db.add(row)
    db.flush()
    waiting_event(db, ctx, request, row, "created")
    db.commit()
    return waiting_view(db, row)


@router.patch("/waitlist/{identifier}")
def update_waiting(
    identifier: UUID,
    body: s.WaitlistInput,
    db: DB,
    request: Request,
    ctx=authorize("waitlist.manage"),
):
    row = waiting_row(db, ctx, identifier)
    branch, customer = validate_waiting(db, ctx, body)
    if row.status != "WAITING" or row.expires_at <= utcnow() or branch.id != row.branch_id:
        raise HTTPException(409, "La solicitud no se puede modificar.")
    row.customer_id, row.selection, row.expires_at = (
        customer.id,
        body.model_dump(mode="json"),
        body.end,
    )
    waiting_event(db, ctx, request, row, "updated")
    db.commit()
    return waiting_view(db, row)


@router.post("/waitlist/{identifier}/offer")
def offer_waiting(
    identifier: UUID,
    body: s.WaitlistOffer,
    db: DB,
    request: Request,
    ctx=authorize("waitlist.manage"),
):
    row = waiting_row(db, ctx, identifier)
    waiting = s.WaitlistInput.model_validate(row.selection)
    branch = get_branch(db, ctx, row.branch_id)
    if row.status != "WAITING" or not max(utcnow(), waiting.start) <= body.start < waiting.end:
        raise HTTPException(409, "La solicitud o el horario no admite una oferta.")
    selection = s.Selection(
        branch_id=branch.id,
        start=body.start,
        package_id=waiting.package_id,
        services=waiting.services,
    )
    plan = exact_plan(db, ctx.id, branch, selection)
    if plan["end"] > waiting.end:
        raise HTTPException(409, "La atención termina fuera del período solicitado.")
    hold = a.Hold(
        tenant_id=ctx.id,
        branch_id=branch.id,
        session_hash=user_id(ctx),
        selection=selection.model_dump(mode="json"),
        expires_at=min(body.start, utcnow() + timedelta(minutes=settings(db, ctx.id).hold_minutes)),
    )
    db.add(hold)
    db.flush()
    for step in plan["steps"]:
        allocate(db, ctx.id, branch.id, step, hold=hold.id)
    row.status, row.hold_id = "OFFERED", hold.id
    waiting_event(db, ctx, request, row, "offered")
    queue(
        db,
        ctx.id,
        branch.id,
        row.customer_id,
        "appointment_slot_offered",
        f"offer:{hold.id}",
        start=body.start,
        expires=hold.expires_at,
    )
    db.commit()
    return waiting_view(db, row)


@router.post("/waitlist/{identifier}/convert")
def convert_waiting(identifier: UUID, db: DB, request: Request, ctx=authorize("waitlist.manage")):
    require(db, ctx, "appointments.create")
    row = waiting_row(db, ctx, identifier)
    if row.status == "CONVERTED":
        return waiting_view(db, row)
    hold = db.get(a.Hold, row.hold_id) if row.hold_id else None
    if (
        row.status != "OFFERED"
        or not hold
        or hold.status != "ACTIVE"
        or hold.expires_at <= utcnow()
    ):
        raise HTTPException(409, "La oferta ya no está disponible.")
    branch = get_branch(db, ctx, row.branch_id)
    customer = record(db, ctx.id, m.Customer, row.customer_id, ctx, active=True)
    selection = s.Selection.model_validate(hold.selection)
    plan = exact_plan(db, ctx.id, branch, selection, hold=hold.id)
    result = persist_appointment(
        db,
        ctx.tenant,
        branch,
        selection,
        plan,
        customer,
        request,
        actor=user_id(ctx),
        origin="WAITLIST",
        booking=settings(db, ctx.id),
    )
    row.status, row.appointment_id, hold.status = "CONVERTED", result.id, "CONSUMED"
    release(db, a.Allocation.hold_id == hold.id)
    waiting_event(db, ctx, request, row, "converted")
    db.commit()
    return waiting_view(db, row)


@router.post("/waitlist/{identifier}/cancel")
def cancel_waiting(identifier: UUID, db: DB, request: Request, ctx=authorize("waitlist.manage")):
    row = waiting_row(db, ctx, identifier)
    if row.status not in {"WAITING", "OFFERED"}:
        raise HTTPException(409, "La solicitud ya está cerrada.")
    if row.hold_id:
        hold = db.get(a.Hold, row.hold_id)
        if hold.status == "ACTIVE":
            hold.status = "RELEASED"
            release(db, a.Allocation.hold_id == hold.id)
    row.status = "CANCELLED"
    waiting_event(db, ctx, request, row, "cancelled")
    db.commit()
    return waiting_view(db, row)


def occurrences(db, tenant, branch, body):
    if body.origin != "INTERNAL" or any(index < 0 or index >= body.count for index in body.exclude):
        raise HTTPException(422, "Revisa las ocurrencias de la serie.")
    zone = ZoneInfo(branch.timezone)
    first = body.start.astimezone(zone)
    maximum = settings(db, tenant).recurrence_limit
    if (
        body.count > maximum
        or (body.weekdays - set(range(7)))
        or (body.frequency == "CUSTOM" and not body.weekdays)
    ):
        raise HTTPException(422, "Revisa los días y el máximo de ocurrencias del salón.")
    if body.until and not first.date() <= body.until <= first.date() + timedelta(days=1096):
        raise HTTPException(422, "Revisa la fecha final de la serie.")
    custom = first
    for index in range(body.count):
        if body.frequency == "CUSTOM":
            while custom.weekday() not in body.weekdays:
                custom += timedelta(days=1)
            local = custom
            custom += timedelta(days=1)
        elif body.frequency == "MONTHLY":
            year, month = divmod(first.year * 12 + first.month - 1 + index, 12)
            local = first.replace(
                year=year, month=month + 1, day=min(first.day, monthrange(year, month + 1)[1])
            )
        else:
            local = first + timedelta(weeks=index * (2 if body.frequency == "BIWEEKLY" else 1))
        if body.until and local.date() > body.until:
            break
        if index in body.exclude:
            continue
        start = local.astimezone(UTC)
        if start.astimezone(zone).replace(tzinfo=None) != local.replace(
            tzinfo=None
        ) or local.replace(fold=1).astimezone(UTC) != local.replace(fold=0).astimezone(UTC):
            selection = s.Selection(
                branch_id=branch.id, start=start, services=body.services, package_id=body.package_id
            )
            yield index, selection, None
            continue
        if start < utcnow():
            raise HTTPException(422, "La serie incluye una fecha pasada.")
        selection = s.Selection(
            branch_id=branch.id, start=start, services=body.services, package_id=body.package_id
        )
        try:
            yield index, selection, exact_plan(db, tenant, branch, selection)
        except HTTPException as failure:
            if failure.status_code != 409:
                raise
            yield index, selection, None


@router.post("/appointment-series/preview")
def preview_series(body: s.Recurrence, db: DB, ctx=authorize("appointments.create")):
    branch = get_branch(db, ctx, body.branch_id)
    return {
        "occurrences": [
            {
                "index": index,
                "start": selection.start,
                "available": plan is not None,
                "end": plan["end"] if plan else None,
            }
            for index, selection, plan in occurrences(db, ctx.id, branch, body)
        ]
    }


@router.post("/appointment-series", status_code=201)
def create_series(
    body: s.Recurrence,
    db: DB,
    request: Request,
    key: Idempotency,
    ctx=authorize("appointments.create"),
):
    branch = get_branch(db, ctx, body.branch_id)

    def execute():
        plans = list(occurrences(db, ctx.id, branch, body))
        if not plans or any(plan is None for _, _, plan in plans):
            raise HTTPException(409, "Revisa o excluye explícitamente las fechas incompatibles.")
        if body.customer:
            require(db, ctx, "customers.create")
            customer = create_customer(db, ctx.id, branch.id, body.customer, "INTERNAL")
        else:
            require(db, ctx, "customers.view")
            customer = record(db, ctx.id, m.Customer, body.customer_id, ctx, active=True)
            if customer.data["branch_id"] not in {None, branch.id}:
                raise HTTPException(404, "Cliente no disponible para esta sucursal.")
        series = str(uuid4())
        booking = settings(db, ctx.id)
        identifiers = []
        for position, (_, selection, _) in enumerate(plans):
            plan = exact_plan(db, ctx.id, branch, selection)
            row = persist_appointment(
                db,
                ctx.tenant,
                branch,
                selection,
                plan,
                customer,
                request,
                actor=user_id(ctx),
                pending=body.pending,
                notes=body.notes,
                booking=booking,
            )
            row.series_key = series
            if position == 0:
                log_event(
                    db,
                    row,
                    user_id(ctx),
                    request,
                    "series_created",
                    frequency=body.frequency,
                    count=len(plans),
                )
            identifiers.append(row.id)
        return {"series": series, "appointments": identifiers}

    return idempotent(
        db, ctx.id, user_id(ctx), "series", key, body.model_dump(mode="json"), execute
    )


@router.get("/appointment-series")
def series_list(
    db: DB, branch_id: UUID, page: int = Query(1, ge=1), ctx=authorize("calendar.view_all")
):
    branch = get_branch(db, ctx, branch_id)
    query = list_scope(db, ctx).where(
        a.Appointment.branch_id == branch.id, a.Appointment.series_key.is_not(None)
    )
    keys = list(
        db.scalars(
            query.with_only_columns(a.Appointment.series_key)
            .distinct()
            .order_by(a.Appointment.series_key)
            .offset((page - 1) * 25)
            .limit(26)
        )
    )
    groups = defaultdict(list)
    for row in db.scalars(
        query.where(a.Appointment.series_key.in_(keys[:25])).order_by(a.Appointment.start)
    ):
        groups[row.series_key].append(row)
    result = []
    for key, rows in groups.items():
        event = db.scalar(
            select(a.BookingEvent)
            .where(
                a.BookingEvent.appointment_id.in_([row.id for row in rows]),
                a.BookingEvent.kind == "series_created",
            )
            .limit(1)
        )
        customer = db.get(m.Customer, rows[0].customer_id)
        steps = appointment_steps(db, rows[0].id)
        result.append(
            {
                "id": key,
                "customer": customer.name,
                "frequency": event.details["frequency"] if event else None,
                "services": [step.snapshot["service_name"] for step in steps],
                "specialists": list(
                    dict.fromkeys(step.snapshot["specialist_name"] for step in steps)
                ),
                "states": dict(Counter(row.status for row in rows)),
                "items": [
                    {"id": row.id, "start": row.start, "version": row.version, "status": row.status}
                    for row in rows
                ],
            }
        )
    return {"items": result, "has_more": len(keys) > 25}


@router.post("/appointment-series/{identifier}/reschedule/{occurrence}")
def shift_series(
    identifier: UUID,
    occurrence: UUID,
    body: s.Reschedule,
    db: DB,
    request: Request,
    ctx=authorize("appointments.reschedule"),
):
    require(db, ctx, "calendar.view_all")
    anchor = get_appointment(db, ctx, occurrence)
    if (
        anchor.series_key != str(identifier)
        or anchor.start <= utcnow()
        or body.start <= utcnow()
        or body.duration_minutes
    ):
        raise HTTPException(422, "Selecciona una ocurrencia futura y un nuevo horario.")
    if anchor.version != body.version or anchor.status not in {
        "CONFIRMED",
        "PENDING_CONFIRMATION",
        "PENDING_DEPOSIT",
    }:
        raise HTTPException(409, "La ocurrencia cambió o ya no es editable.")
    rows = list(
        db.scalars(
            list_scope(db, ctx).where(
                a.Appointment.series_key == str(identifier),
                a.Appointment.branch_id == anchor.branch_id,
                a.Appointment.start >= anchor.start,
                a.Appointment.status.in_(["CONFIRMED", "PENDING_CONFIRMATION", "PENDING_DEPOSIT"]),
            )
        )
    )
    branch = get_branch(db, ctx, anchor.branch_id)
    zone = ZoneInfo(branch.timezone)
    delta = body.start.astimezone(zone).replace(tzinfo=None) - anchor.start.astimezone(
        zone
    ).replace(tzinfo=None)
    release(db, a.Allocation.appointment_id.in_([row.id for row in rows]))
    for row in rows:
        target = row.start.astimezone(zone).replace(tzinfo=None) + delta
        start = datetime.combine(target.date(), target.time(), zone)
        if (
            start.astimezone(UTC).astimezone(zone).replace(tzinfo=None) != target
            or start.replace(fold=1).utcoffset() != start.utcoffset()
        ):
            raise HTTPException(409, "Una nueva fecha tiene una hora local ambigua o inexistente.")
        reschedule(
            db,
            row,
            branch,
            body.model_copy(update={"start": start, "version": row.version}),
            user_id(ctx),
            request,
        )
        db.flush()
    db.commit()
    return {"changed": len(rows)}


@router.post("/appointment-series/{identifier}/cancel")
def cancel_series(
    identifier: UUID,
    request: Request,
    db: DB,
    reason: str = Query(min_length=1, max_length=250),
    ctx=authorize("appointments.cancel"),
):
    rows = list(
        db.scalars(
            list_scope(db, ctx).where(
                a.Appointment.series_key == str(identifier),
                a.Appointment.start > utcnow(),
                a.Appointment.status.in_(["CONFIRMED", "PENDING_CONFIRMATION", "PENDING_DEPOSIT"]),
            )
        )
    )
    for row in rows:
        transition(
            db, row, "cancel", s.Version(version=row.version, reason=reason), user_id(ctx), request
        )
    db.commit()
    return {"cancelled": len(rows)}


@router.get("/reports/appointments")
@router.get("/reports/occupancy")
@router.get("/reports/cancellations")
@router.get("/reports/resources")
def reports(
    request: Request,
    start: AwareDatetime,
    end: AwareDatetime,
    db: DB,
    branch_id: UUID,
    format: str = "json",
    specialist_id: UUID | None = None,
    service_id: UUID | None = None,
    category_id: UUID | None = None,
    origin: str | None = None,
    ctx=authorize("appointment_reports.view"),
):
    if not start < end <= start + timedelta(days=93):
        raise HTTPException(422, "Selecciona un período de hasta 93 días.")
    branch = get_branch(db, ctx, branch_id)
    rows = list(
        db.scalars(
            list_scope(db, ctx).where(
                a.Appointment.branch_id == branch.id,
                a.Appointment.start < end,
                a.Appointment.end > start,
            )
        )
    )
    view = request.url.path.rsplit("/", 1)[-1]
    details = {row.id: appointment_steps(db, row.id) for row in rows}
    rows = [
        row
        for row in rows
        if (not origin or row.origin == origin)
        and (
            not any((specialist_id, service_id, category_id))
            or any(
                (not specialist_id or step.specialist_id == str(specialist_id))
                and (not service_id or step.service_id == str(service_id))
                and (not category_id or step.snapshot.get("category_id") == str(category_id))
                for step in details[row.id]
            )
        )
    ]
    if format in {"csv", "xlsx", "pdf"}:
        require(db, ctx, "appointments.export")
        headers = ["Código", "Inicio UTC", "Fin UTC", "Estado", "Origen", "Estimado", "Anticipo"]
        exports = [
            [
                row.code,
                row.start.isoformat(),
                row.end.isoformat(),
                row.status,
                row.origin,
                row.price_minor,
                row.deposit_received,
            ]
            for row in rows
        ]
        if format == "csv":
            return csv_export(headers, exports, "citas")
        require(db, ctx, "appointment_reports.export_advanced")
        if format == "xlsx":
            return xlsx_export(headers, exports, "citas")
        return pdf(
            [
                "Reporte de citas",
                " | ".join(headers),
                *(" | ".join(map(str, line)) for line in exports),
            ],
            "citas",
        )
    if format != "json":
        raise HTTPException(422, "Selecciona JSON o CSV.")
    if view == "cancellations":
        return {
            "states": dict(
                Counter(row.status for row in rows if row.status in {"CANCELLED", "NO_SHOW"})
            )
        }
    if view in {"occupancy", "resources"}:
        grouped = defaultdict(list)
        for item in active_allocations(db, ctx.id, start, end):
            key = item.resource_id if view == "resources" else item.specialist_id
            if key and item.branch_id == branch.id and item.appointment_id:
                grouped[key].append((max(start, item.start), min(end, item.end), item.quantity))
        station_report = view == "resources"
        model = m.Resource if station_report else m.Employee
        people = list(
            db.scalars(ctx.query(model).where(model.state == "ACTIVE").order_by(model.name))
        )
        zone = ZoneInfo(branch.timezone)
        first = start.astimezone(zone).date()
        last = (end - timedelta(microseconds=1)).astimezone(zone).date()
        full_hours = {}
        day = first
        while day <= last:
            full_hours[day] = opening_windows(db, ctx.id, branch, day)
            day += timedelta(days=1)
        output = []
        for item in people:
            if station_report and (
                item.branch_id != branch.id or item.data["operational_status"] != "AVAILABLE"
            ):
                continue
            if not station_report and (
                not item.data["specialist"] or branch.id not in item.data["branches"]
            ):
                continue
            schedule = station_windows if station_report else worker_windows
            windows = union(
                [
                    interval
                    for day, opening in full_hours.items()
                    for interval in schedule(item, branch, day, opening)
                ]
            )
            count = item.data["capacity"] if station_report else 1
            supply = count * sum(
                max(0, (min(end, right) - max(start, left)).total_seconds()) / 60
                for left, right in windows
            )
            used = sum(
                (right - left).total_seconds() * quantity / 60
                for left, right, quantity in grouped[item.id]
            )
            output.append(
                {
                    "id": item.id,
                    "name": item.name,
                    "reserved_unit_minutes": used,
                    "available_unit_minutes": supply,
                    "occupancy_percent": round(100 * used / supply, 2) if supply else None,
                }
            )
        return {"items": output}
    services = Counter(step.snapshot["service_name"] for row in rows for step in details[row.id])
    zone = ZoneInfo(branch.timezone)
    return {
        "total": len(rows),
        "states": dict(Counter(row.status for row in rows)),
        "origins": dict(Counter(row.origin for row in rows)),
        "services": dict(services),
        "days": dict(Counter(row.start.astimezone(zone).date().isoformat() for row in rows)),
        "estimated_minor": sum(
            row.price_minor for row in rows if row.status not in {"CANCELLED", "NO_SHOW"}
        ),
        "deposits_minor": sum(row.deposit_received for row in rows),
        "currency": ctx.tenant.currency,
    }
