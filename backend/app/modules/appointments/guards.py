from collections import defaultdict
from datetime import timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select

from app.database.base import utcnow
from app.modules.appointments import models as a
from app.modules.appointments.engine import active_allocations, peak_load
from app.modules.operations import models as m
from app.modules.operations.appointments_prep import (
    covers,
    opening_windows,
    station_windows,
    worker_windows,
)
from app.modules.operations.service import blockers, remove_intervals, weekly
from app.modules.tenants.models import Branch


def ensure_calendar_compatible(
    db, tenant, *, employee=None, resource=None, branch=None, hours=None
):
    now = utcnow()
    conflicts = set()
    selected = defaultdict(list)
    for item in active_allocations(db, tenant, now, now + timedelta(days=3650)):
        if employee and item.specialist_id != employee.id:
            continue
        if resource and item.resource_id != resource.id:
            continue
        if branch and item.branch_id != branch.id:
            continue
        selected[item.branch_id].append(item)
    for branch_id, allocations in selected.items():
        location = branch or db.scalar(select(Branch).filter_by(id=branch_id, tenant_id=tenant))
        zone = ZoneInfo(location.timezone)
        for item in allocations:
            first = item.start.astimezone(zone).date()
            last = (item.end - timedelta(microseconds=1)).astimezone(zone).date()
            windows = []
            for index in range((last - first).days + 1):
                day = first + timedelta(days=index)
                opening = (
                    remove_intervals(
                        weekly(hours["shifts"], day, location.timezone), blockers(hours["closures"])
                    )
                    if hours is not None
                    else opening_windows(db, tenant, location, day)
                )
                if employee:
                    hold = db.get(a.Hold, item.hold_id) if item.hold_id else None
                    public_hold = bool(hold and len(hold.session_hash) == 64)
                    opening = (
                        worker_windows(employee, location, day, opening)
                        if (
                            employee.state == "ACTIVE"
                            and employee.data["specialist"]
                            and branch_id in employee.data["branches"]
                            and (
                                not public_hold
                                or (employee.data["public"] and employee.data["accepts_public"])
                            )
                        )
                        else []
                    )
                if resource:
                    opening = (
                        station_windows(resource, location, day, opening)
                        if (
                            resource.state == "ACTIVE"
                            and resource.data["operational_status"] == "AVAILABLE"
                            and peak_load(allocations, item.start, item.end)
                            <= resource.data["capacity"]
                        )
                        else []
                    )
                windows.extend(opening)
            if not covers(windows, max(item.start, now), item.end):
                conflicts.add(item.appointment_id or item.hold_id)
    if conflicts:
        raise HTTPException(
            409,
            f"El cambio afecta {len(conflicts)} citas o reservas temporales. Resuelve sus horarios antes de guardar.",
        )


def check_changed_record(db, row, fields):
    if isinstance(row, m.Employee) and fields & {
        "shifts",
        "absences",
        "state",
        "branches",
        "specialist",
        "public",
        "accepts_public",
    }:
        ensure_calendar_compatible(db, row.tenant_id, employee=row)
    if isinstance(row, m.Resource) and fields & {
        "shifts",
        "blocks",
        "state",
        "branch_id",
        "operational_status",
        "capacity",
    }:
        ensure_calendar_compatible(db, row.tenant_id, resource=row)
    if isinstance(row, m.Service) and fields & {"state", "variants", "offers"}:
        validate_service_calendar(db, row)


def validate_service_calendar(db, service):
    from app.modules.operations.service import offer_for

    variants = {item["code"] for item in service.data["variants"] if item["state"] == "ACTIVE"}
    relevant = db.execute(
        select(a.Appointment, a.AppointmentService)
        .join(
            a.AppointmentService,
            a.AppointmentService.appointment_id == a.Appointment.id,
        )
        .where(
            a.Appointment.tenant_id == service.tenant_id,
            a.Appointment.end > utcnow(),
            a.Appointment.status.not_in(["CANCELLED", "COMPLETED", "NO_SHOW"]),
            a.AppointmentService.service_id == service.id,
            a.AppointmentService.status != "CANCELLED",
        )
    )
    affected = {
        appointment.code
        for appointment, step in relevant
        if service.state != "ACTIVE"
        or offer_for(service, appointment.branch_id) is None
        or (step.snapshot.get("variant_code") and step.snapshot["variant_code"] not in variants)
    }
    if affected:
        raise HTTPException(
            409, "Resuelve primero las citas afectadas: " + ", ".join(sorted(affected)[:8])
        )
