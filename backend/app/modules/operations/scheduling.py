from datetime import date, timedelta
from hashlib import sha256
from json import dumps
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Request
from pydantic import Field

from app.database.base import utcnow
from app.dependencies.access import DB
from app.modules.audit.service import audit
from app.modules.operations import models as m
from app.modules.operations import schemas as s
from app.modules.operations.router import router
from app.modules.operations.service import (
    authorize,
    distinct,
    get_branch,
    persist,
    record,
    validate_shifts,
    view,
)
from app.shared.api import Input

MAX_DAY = date.max.isoformat()


class ScheduleChange(Input):
    branch_id: UUID
    employee_ids: list[UUID] = Field(min_length=1, max_length=50)
    start: date
    end: date
    source: Literal["TEMPLATE", "EMPLOYEE", "MANUAL"]
    template_id: UUID | None = None
    source_employee_id: UUID | None = None
    source_branch_id: UUID | None = None
    source_week: date | None = None
    source_weekday: int | None = Field(default=None, ge=0, le=6)
    weekdays: list[int] = Field(default_factory=list, max_length=7)
    shifts: list[s.Shift] = Field(default_factory=list, max_length=100)
    replace_start: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    replace: bool = False


class ScheduleApply(ScheduleChange):
    confirmation: str = Field(pattern=r"^[0-9a-f]{64}$")


def template_row(db, ctx, identifier):
    row = record(db, ctx.id, m.Policy, identifier, ctx, active=True)
    if row.name == "booking" or row.name.startswith("branch:") or not row.data.get("shifts"):
        raise HTTPException(404, "Plantilla no disponible.")
    return row


@router.post("/schedule-templates/{identifier}/duplicate", status_code=201)
def duplicate_template(
    identifier: UUID, body: s.Item, db: DB, request: Request, ctx=authorize("schedules.manage")
):
    from app.modules.operations.router import validate
    from app.modules.operations.service import all_branches

    all_branches(ctx)
    template = template_row(db, ctx, identifier)
    values = s.ScheduleTemplate(name=body.name, state="ACTIVE", shifts=template.data["shifts"])
    validate(db, ctx, m.Policy, values)
    row = m.Policy(
        tenant_id=ctx.id,
        name=values.name,
        data={"shifts": values.model_dump(mode="json")["shifts"]},
    )
    return view(persist(db, ctx, request, row, "operations.schedule_template_duplicated"))


def source_shifts(db, ctx, body):
    if body.source == "MANUAL":
        return [row.model_dump(mode="json") for row in body.shifts]
    if body.source == "TEMPLATE":
        return template_row(db, ctx, body.template_id).data["shifts"]
    if not body.source_week or body.source_week.weekday() != 0 or not body.source_branch_id:
        raise HTTPException(422, "Selecciona la sucursal y el lunes de la semana de origen.")
    worker = record(db, ctx.id, m.Employee, body.source_employee_id, ctx, active=True)
    branch = get_branch(db, ctx, body.source_branch_id)
    selected = []
    for row in worker.data["shifts"]:
        day = body.source_week + timedelta(days=row["weekday"])
        if row["branch_id"] == branch.id and (row["valid_from"] or "") <= day.isoformat() <= (
            row["valid_until"] or MAX_DAY
        ):
            if body.source_weekday is None or row["weekday"] == body.source_weekday:
                selected.append(row)
    return selected


def schedule_plan(db, ctx, body):
    branch = get_branch(db, ctx, body.branch_id)
    if (
        not utcnow().astimezone(ZoneInfo(branch.timezone)).date()
        < body.start
        <= body.end
        < date.max
    ):
        raise HTTPException(422, "Selecciona un período futuro a partir de mañana.")
    if any(day not in range(7) for day in body.weekdays) or (
        body.weekdays and body.source_weekday is None
    ):
        raise HTTPException(422, "Selecciona un día de origen y días de destino válidos.")
    distinct(body.weekdays)
    distinct(body.employee_ids)
    if body.replace_start and (
        not body.replace or body.source != "MANUAL" or body.source_weekday is None
    ):
        raise HTTPException(422, "Selecciona el turno que se sustituirá.")
    selected = source_shifts(db, ctx, body)
    if body.source != "MANUAL" and not selected:
        raise HTTPException(422, "El origen no contiene turnos para la selección.")
    start, end = body.start.isoformat(), body.end.isoformat()
    inserts = [
        {**row, "branch_id": branch.id, "weekday": day, "valid_from": start, "valid_until": end}
        for row in selected
        for day in body.weekdays or [row["weekday"]]
        if (body.start + timedelta(days=(day - body.start.weekday()) % 7)) <= body.end
    ]
    affected = (
        set(body.weekdays)
        if body.weekdays
        else ({row["weekday"] for row in inserts} or set(range(7)))
    )
    if body.replace_start:
        affected = {body.source_weekday}
    output = []
    conflicts = []
    for identifier in body.employee_ids:
        employee = record(db, ctx.id, m.Employee, identifier, ctx, active=True)
        before = employee.data["shifts"]
        kept, replaced = [], []
        if branch.id not in employee.data["branches"]:
            conflicts.append(
                {
                    "id": employee.id,
                    "name": employee.name,
                    "detail": "El empleado no está asignado a la sucursal.",
                }
            )
            continue
        for row in before:
            if (
                not body.replace
                or row["branch_id"] != branch.id
                or row["weekday"] not in affected
                or (body.replace_start and row["start"][:5] != body.replace_start)
                or (row["valid_until"] or MAX_DAY) < start
                or (row["valid_from"] or "") > end
            ):
                kept.append(row)
                continue
            replaced.append(row)
            if (row["valid_from"] or "") < start:
                kept.append({**row, "valid_until": (body.start - timedelta(days=1)).isoformat()})
            if (row["valid_until"] or MAX_DAY) > end:
                kept.append({**row, "valid_from": (body.end + timedelta(days=1)).isoformat()})
        after = kept + inserts
        zones = {key: get_branch(db, ctx, key).timezone for key in employee.data["branches"]}
        try:
            if len(after) > 100:
                raise HTTPException(422, "El empleado supera cien turnos vigentes e históricos.")
            validate_shifts([s.BranchShift.model_validate(item) for item in after], zones)
        except HTTPException as failure:
            conflicts.append({"id": employee.id, "name": employee.name, "detail": failure.detail})
        output.append((employee, before, after, replaced))
    data = body.model_dump(mode="json", exclude={"confirmation"})
    fingerprint = sha256(
        dumps(
            [ctx.id, data, [(row.id, before, after) for row, before, after, _ in output]],
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    return output, conflicts, fingerprint


@router.post("/schedule-changes/preview")
def preview_change(body: ScheduleChange, db: DB, ctx=authorize("schedules.manage")):
    rows, conflicts, fingerprint = schedule_plan(db, ctx, body)
    return {
        "conflicts": conflicts,
        "confirmation": fingerprint if not conflicts else None,
        "employees": [
            {
                "id": row.id,
                "name": row.name,
                "removed": replaced,
                "added": [item for item in after if item not in before],
            }
            for row, before, after, replaced in rows
        ],
    }


@router.post("/schedule-changes/apply")
def apply_change(body: ScheduleApply, db: DB, request: Request, ctx=authorize("schedules.manage")):
    from app.modules.appointments.guards import ensure_calendar_compatible
    from app.modules.appointments.realtime import signal

    rows, conflicts, fingerprint = schedule_plan(db, ctx, body)
    if conflicts or body.confirmation != fingerprint:
        raise HTTPException(
            409, "Los horarios cambiaron o contienen conflictos. Genera otra vista previa."
        )
    for employee, _before, after, _replaced in rows:
        employee.data = {**employee.data, "shifts": after}
        ensure_calendar_compatible(db, ctx.id, employee=employee)
        audit(
            db,
            request,
            "operations.schedule_batch_applied",
            "employees",
            record=employee.id,
            **ctx.audit_kwargs(),
        )
    signal(db, ctx.id, str(body.branch_id), "availability.changed")
    db.commit()
    return {"changed": len(rows)}
