from collections import Counter, defaultdict
from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Query
from pydantic import AwareDatetime

from app.database.base import utcnow
from app.dependencies.access import DB
from app.modules.appointments import models as a
from app.modules.appointments.router import router
from app.modules.appointments.service import appointment_steps, list_scope
from app.modules.operations import models as m
from app.modules.operations.appointments_prep import (
    opening_windows,
    station_windows,
    union,
    worker_windows,
)
from app.modules.operations.service import authorize, get_branch, intersects, require
from app.shared.documents import csv_export, pdf, xlsx_export


def minutes(intervals):
    return sum((right - left).total_seconds() / 60 for left, right in union(intervals))


def occupation(db, ctx, branch, start, end, rows, *, resources=False):
    zone = ZoneInfo(branch.timezone)
    first = start.astimezone(zone).date()
    last = (end - timedelta(microseconds=1)).astimezone(zone).date()
    days = [first + timedelta(days=index) for index in range((last - first).days + 1)]
    opening = {day: opening_windows(db, ctx.id, branch, day) for day in days}
    pools = defaultdict(list)
    allocations = db.scalars(
        ctx.query(a.Allocation).where(
            a.Allocation.appointment_id.in_(
                [
                    row.id
                    for row in rows
                    if row.status not in {"CANCELLED", "NO_SHOW"}
                    and (not row.expires_at or row.expires_at > utcnow())
                ]
            ),
            a.Allocation.branch_id == branch.id,
            a.Allocation.released.is_(False),
            a.Allocation.start < end,
            a.Allocation.end > start,
        )
    )
    for item in allocations:
        pools[item.resource_id if resources else item.specialist_id].append(item)
    supply = used = 0.0
    for item in db.scalars(
        ctx.query(m.Resource if resources else m.Employee).filter_by(state="ACTIVE")
    ):
        if resources:
            if item.branch_id != branch.id or item.data["operational_status"] != "AVAILABLE":
                continue
            quantity, schedule = item.data["capacity"], station_windows
        else:
            if not item.data["specialist"] or branch.id not in item.data["branches"]:
                continue
            quantity, schedule = 1, worker_windows
        windows = intersects(
            [(start, end)],
            union([window for day in days for window in schedule(item, branch, day, opening[day])]),
        )
        supply += quantity * minutes(windows)
        if resources:
            used += sum(
                allocation.quantity
                * minutes(intersects(windows, [(allocation.start, allocation.end)]))
                for allocation in pools[item.id]
            )
        else:
            used += minutes(
                intersects(windows, union([(entry.start, entry.end) for entry in pools[item.id]]))
            )
    return used, supply


def percent(used, available):
    return round(100 * used / available, 2) if available else None


@router.get("/reports/consolidated-appointments")
def consolidated(
    start: AwareDatetime,
    end: AwareDatetime,
    db: DB,
    branch_id: Annotated[list[UUID] | None, Query(max_length=25)] = None,
    status: str | None = None,
    origin: str | None = None,
    specialist_id: UUID | None = None,
    service_id: UUID | None = None,
    category_id: UUID | None = None,
    format: Literal["json", "csv", "xlsx", "pdf"] = "json",
    ctx=authorize("appointment_reports.consolidated"),
):
    require(db, ctx, "calendar.view_all")
    require(db, ctx, "appointment_reports.view")
    if not start < end <= start + timedelta(days=93):
        raise HTTPException(422, "Selecciona un período de hasta 93 días.")
    branches = (
        [get_branch(db, ctx, item) for item in dict.fromkeys(branch_id)]
        if branch_id
        else ctx.branches
    )
    query = list_scope(db, ctx).where(
        a.Appointment.branch_id.in_([branch.id for branch in branches]),
        a.Appointment.start < end,
        a.Appointment.end > start,
    )
    if status:
        query = query.where(a.Appointment.status == status)
    if origin:
        query = query.where(a.Appointment.origin == origin)
    rows, money = defaultdict(list), defaultdict(lambda: [0, 0])
    services, specialists = defaultdict(Counter), defaultdict(Counter)
    actual = defaultdict(list)
    for item in db.scalars(query):
        steps = [
            step
            for step in appointment_steps(db, item.id)
            if (not specialist_id or step.specialist_id == str(specialist_id))
            and (not service_id or step.service_id == str(service_id))
            and (not category_id or step.snapshot.get("category_id") == str(category_id))
        ]
        if not steps:
            continue
        rows[item.branch_id].append(item)
        if item.status not in {"CANCELLED", "NO_SHOW"}:
            money[item.currency][0] += item.price_minor
        money[item.currency][1] += item.deposit_received
        for step in steps:
            services[item.branch_id][step.snapshot["service_name"]] += 1
            specialists[item.branch_id][step.snapshot["specialist_name"]] += 1
            if step.actual_start and step.actual_end:
                actual[item.branch_id].append((step.actual_start, step.actual_end))
    detail = []
    for branch in branches:
        appointments = rows[branch.id]
        occupied, available = occupation(db, ctx, branch, start, end, appointments)
        used, capacity = occupation(db, ctx, branch, start, end, appointments, resources=True)
        detail.append(
            {
                "name": branch.name,
                "branch_id": branch.id,
                "total": len(appointments),
                "states": dict(Counter(item.status for item in appointments)),
                "origins": dict(Counter(item.origin for item in appointments)),
                "services": dict(services[branch.id]),
                "specialists": dict(specialists[branch.id]),
                "reserved_minutes": occupied,
                "available_minutes": available,
                "actual_visit_minutes": minutes(
                    intersects([(start, end)], union(actual[branch.id]))
                ),
                "used_capacity_minutes": used,
                "available_capacity_minutes": capacity,
                "occupancy_percent": percent(occupied, available),
                "resource_percent": percent(used, capacity),
            }
        )
    result = {
        "total": sum(item["total"] for item in detail),
        "branches": detail,
        "occupancy_percent": percent(
            sum(item["reserved_minutes"] for item in detail),
            sum(item["available_minutes"] for item in detail),
        ),
        "resources_percent": percent(
            sum(item["used_capacity_minutes"] for item in detail),
            sum(item["available_capacity_minutes"] for item in detail),
        ),
        "money": {
            key: {"estimated_minor": values[0], "confirmed_deposits_minor": values[1]}
            for key, values in money.items()
        },
    }
    if format == "json":
        return result
    require(db, ctx, "appointments.export")
    if format != "csv":
        require(db, ctx, "appointment_reports.export_advanced")
    headers = [
        "Sucursal",
        "Citas",
        "Minutos reservados",
        "Minutos disponibles",
        "Ocupación %",
        "Utilización de recursos %",
    ]
    values = [
        [ctx.tenant.name, start.isoformat(), end.isoformat(), utcnow().isoformat()],
        ["Estado", status or "", "Origen", origin or ""],
        [
            "Especialista",
            specialist_id or "",
            "Servicio",
            service_id or "",
            "Categoría",
            category_id or "",
        ],
        *[
            [
                item["name"],
                item["total"],
                item["reserved_minutes"],
                item["available_minutes"],
                item["occupancy_percent"],
                item["resource_percent"],
            ]
            for item in detail
        ],
        [
            "Total",
            result["total"],
            "",
            "",
            result["occupancy_percent"],
            result["resources_percent"],
        ],
        *[
            [code, "Valor estimado", val[0], "Anticipos confirmados", val[1]]
            for code, val in money.items()
        ],
    ]
    if format == "pdf":
        return pdf([" | ".join(map(str, row)) for row in [headers, *values]], "citas-multisucursal")
    exporter = xlsx_export if format == "xlsx" else csv_export
    return exporter(headers, values, "citas-multisucursal")
