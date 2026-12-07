from datetime import timedelta
from uuid import UUID

from fastapi import HTTPException
from pydantic import AwareDatetime, Field

from app.dependencies.access import DB
from app.modules.operations import models as m
from app.modules.operations import schemas as s
from app.modules.operations.router import branch_hours, router
from app.modules.operations.service import (
    authorize,
    blockers,
    estimate,
    get_branch,
    intersects,
    offer_for,
    query_rows,
    record,
    remove_intervals,
    require,
    weekly,
)
from app.shared.api import Input, required


def union(intervals):
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        elif start < end:
            merged.append((start, end))
    return merged


def covers(intervals, start, end):
    return any(left <= start < end <= right for left, right in union(intervals))


def assignment_for(worker, service, branch_id, variant, day):
    if (
        worker.state != "ACTIVE"
        or not worker.data["specialist"]
        or branch_id not in worker.data["branches"]
    ):
        return None
    return next(
        (
            row
            for row in worker.data["assignments"]
            if row["service_id"] == service.id
            and row["enabled"]
            and (not row["branches"] or branch_id in row["branches"])
            and (not row["variants"] or variant in row["variants"])
            and (not row["starts_on"] or row["starts_on"] <= day.isoformat())
            and (not row.get("ends_on") or day.isoformat() <= row["ends_on"])
        ),
        None,
    )


def requirements(service, branch_id):
    offer = offer_for(service, branch_id) or {}
    return [
        {"resource_id": key, "quantity": 1, "optional": False}
        for key in offer.get("resource_ids", [])
    ] + offer.get("requirements", [])


def has_capacity(resources, needs, start, end):
    active = [row for row, hours in resources if covers(hours, start, end)]
    capacity = {row.id: row.data["capacity"] for row in active}
    for need in needs:
        if need.get("resource_id"):
            identifier = need["resource_id"]
            capacity[identifier] = capacity.get(identifier, 0) - need["quantity"]
    if any(value < 0 for value in capacity.values()):
        return False
    for need in sorted(needs, key=lambda item: not item.get("resource_type_id")):
        if need.get("resource_type_id") or need.get("resource_type"):
            remaining = need["quantity"]
            for row in active:
                if not matches_type(row, need):
                    continue
                taken = min(remaining, capacity[row.id])
                capacity[row.id] -= taken
                remaining -= taken
            if remaining:
                return False
    return True


def matches_type(row, need):
    if need.get("resource_type_id"):
        return row.data.get("resource_type_id") == need["resource_type_id"]
    return row.data["resource_type"].casefold() == need["resource_type"].casefold()


def resource_windows(resources, needs, opening):
    mandatory = [need for need in needs if not need["optional"]]
    if not mandatory:
        return union(opening)
    boundaries = {point for _row, hours in resources for interval in hours for point in interval}
    result = []
    for left, right in union(opening):
        points = [left, *sorted(point for point in boundaries if left < point < right), right]
        for index, start in enumerate(points[:-1]):
            low, high = index + 1, len(points) - 1
            last = index
            while low <= high:
                pivot = (low + high) // 2
                if has_capacity(resources, mandatory, start, points[pivot]):
                    last, low = pivot, pivot + 1
                else:
                    high = pivot - 1
            if last > index and (not result or result[-1][1] < points[last]):
                result.append((start, points[last]))
    return result


def opening_windows(db, tenant, branch, day):
    hours = branch_hours(db, tenant, branch.id)
    return remove_intervals(
        weekly(hours["shifts"], day, branch.timezone), blockers(hours["closures"])
    )


def worker_windows(worker, branch, day, opening):
    worker_hours = weekly(
        [item for item in worker.data["shifts"] if item["branch_id"] == branch.id],
        day,
        branch.timezone,
    )
    return remove_intervals(
        intersects(opening, worker_hours),
        blockers(
            [item for item in worker.data["absences"] if item["branch_id"] in {None, branch.id}]
        ),
    )


def station_windows(row, branch, day, opening):
    schedule = weekly(row.data["shifts"], day, branch.timezone) if row.data["shifts"] else opening
    return remove_intervals(intersects(opening, schedule), blockers(row.data["blocks"]))


def base_windows(db, ctx, worker, service, branch, day):
    opening = opening_windows(db, ctx.id, branch, day)
    available = worker_windows(worker, branch, day, opening)
    needs = requirements(service, branch.id)
    resources = []
    if needs:
        for row in query_rows(db, ctx, m.Resource):
            compatible = row.data.get("service_ids", [])
            if (
                row.branch_id != branch.id
                or row.state != "ACTIVE"
                or row.data["operational_status"] != "AVAILABLE"
                or (compatible and service.id not in compatible)
            ):
                continue
            resources.append((row, station_windows(row, branch, day, opening)))
        return resource_windows(resources, needs, available)
    return union(available)


class CandidateInput(s.Estimate):
    start: AwareDatetime
    end: AwareDatetime


class DetailedEstimate(s.Estimate):
    employee_id: UUID | None = None
    day: s.date | None = None


def calculation(db, ctx, service, branch, body, worker=None, assignment=None):
    result = estimate(db, ctx.id, service, branch.id, body, assignment)
    addons = []
    for choice in body.addons:
        row = record(db, ctx.id, m.Addon, choice.id, active=True)
        addons.append(
            {
                "id": row.id,
                "name": row.name,
                "quantity": choice.quantity,
                "price_minor": row.data["price_minor"] * choice.quantity,
                "minutes": row.data["duration"] * choice.quantity,
            }
        )
    result["breakdown"] = [
        {
            "name": service.name,
            "price_minor": result["price_minor"] - sum(row["price_minor"] for row in addons),
            "minutes": result["duration"] - sum(row["minutes"] for row in addons),
        },
        *addons,
    ]
    result["requirements"] = requirements(service, branch.id)
    result["warnings"] = (
        ["Precio sujeto a confirmación."]
        if service.data["price_type"] in {"VARIABLE", "QUOTE", "FROM"}
        else []
    )
    result["employee_id"] = worker.id if worker else None
    return result


@router.post("/services/estimate-detail")
def estimate_detail(body: DetailedEstimate, db: DB, ctx=authorize("services.view")):
    branch = get_branch(db, ctx, body.branch_id)
    service = record(db, ctx.id, m.Service, body.service_id, ctx, active=True)
    worker = assignment = None
    if body.employee_id:
        require(db, ctx, "specialists.view")
        if not body.day:
            raise HTTPException(422, "Indica la fecha de la asignación.")
        worker = record(db, ctx.id, m.Employee, body.employee_id, ctx, active=True)
        assignment = required(
            assignment_for(worker, service, branch.id, body.variant_code, body.day)
        )
    result = calculation(db, ctx, service, branch, body, worker, assignment)
    result["compatible_specialists"] = (
        [
            {"id": item.id, "name": item.data["professional_name"] or item.name}
            for item in query_rows(db, ctx, m.Employee)
            if assignment_for(item, service, branch.id, body.variant_code, body.day)
        ]
        if body.day and "tenant.specialists.view" in ctx.permissions
        else []
    )
    return result


@router.post("/availability/candidates")
def candidates(body: CandidateInput, db: DB, ctx=authorize("schedules.view")):
    require(db, ctx, "services.view")
    return candidate_list(body, db, ctx)


def candidate_list(body, db, ctx):
    from zoneinfo import ZoneInfo

    require(db, ctx, "services.view")
    branch = get_branch(db, ctx, body.branch_id)
    zone = ZoneInfo(branch.timezone)
    day = body.start.astimezone(zone).date()
    if body.start >= body.end or body.end - body.start > timedelta(days=1):
        raise HTTPException(422, "Selecciona un intervalo válido de hasta 24 horas.")
    service = record(db, ctx.id, m.Service, body.service_id, ctx, active=True)
    estimate(db, ctx.id, service, branch.id, body)
    rows = []
    for worker in query_rows(db, ctx, m.Employee):
        assignment = assignment_for(worker, service, branch.id, body.variant_code, day)
        if not assignment:
            continue
        result = calculation(db, ctx, service, branch, body, worker, assignment)
        duration = timedelta(minutes=result["total_minutes"])
        hours = base_windows(db, ctx, worker, service, branch, day)
        if body.end.astimezone(zone).date() != day:
            following = day + timedelta(days=1)
            if (
                assignment_for(worker, service, branch.id, body.variant_code, following)
                == assignment
            ):
                combined = hours + base_windows(db, ctx, worker, service, branch, following)
                hours = combined if requirements(service, branch.id) else union(combined)
        starts = [
            max(start, body.start)
            for start, finish in hours
            if max(start, body.start) + duration <= min(finish, body.end)
        ]
        if starts:
            rows.append(
                {
                    "id": worker.id,
                    "name": worker.data["professional_name"] or worker.name,
                    "start": min(starts),
                    "end": min(starts) + duration,
                    "estimate": result,
                }
            )
    return {
        "preliminary": True,
        "timezone": branch.timezone,
        "items": sorted(rows, key=lambda row: (row["start"], row["name"], row["id"])),
    }


class PackageSelection(Input):
    service_id: UUID
    variant_code: s.Code | None = None
    addons: list[s.AddonChoice] = Field(default_factory=list, max_length=30)


class PackageEstimate(Input):
    branch_id: UUID
    selections: list[PackageSelection] = Field(default_factory=list, max_length=20)


@router.post("/service-packages/{identifier}/estimate")
def package_estimate(
    identifier: UUID, body: PackageEstimate, db: DB, ctx=authorize("services.view")
):
    package = record(db, ctx.id, m.Package, identifier, ctx, active=True)
    branch = get_branch(db, ctx, body.branch_id)
    if package.data["branches"] and branch.id not in package.data["branches"]:
        raise HTTPException(409, "El paquete no está disponible en esta sucursal.")
    selections = {str(item.service_id): item for item in body.selections}
    package_ids = {item["service_id"] for item in package.data["items"]}
    if len(selections) != len(body.selections) or not set(selections).issubset(package_ids):
        raise HTTPException(422, "Revisa los servicios seleccionados para el paquete.")
    steps = []
    extra = 0
    for item in package.data["items"]:
        service = record(db, ctx.id, m.Service, item["service_id"], ctx, active=True)
        chosen = selections.get(service.id) or PackageSelection(service_id=service.id)
        if item["variant_codes"] and chosen.variant_code not in item["variant_codes"]:
            raise HTTPException(
                422, "Selecciona una variante permitida para cada servicio del paquete."
            )
        step = calculation(db, ctx, service, branch, chosen)
        extra += sum(part["price_minor"] for part in step["breakdown"][1:])
        steps.append({"service_id": service.id, **step})
    return {
        "price_minor": package.data["price_minor"] + extra,
        "total_minutes": sum(step["total_minutes"] for step in steps),
        "advertised_minutes": package.data["duration"],
        "steps": steps,
        "preliminary": True,
    }


class PackageCandidate(PackageEstimate):
    start: AwareDatetime
    end: AwareDatetime


@router.post("/service-packages/{identifier}/availability")
def package_availability(
    identifier: UUID, body: PackageCandidate, db: DB, ctx=authorize("schedules.view")
):
    require(db, ctx, "services.view")
    estimate = package_estimate(identifier, body, db, ctx)
    if body.start >= body.end or body.end - body.start > timedelta(days=1):
        raise HTTPException(422, "Selecciona un intervalo válido de hasta 24 horas.")
    selections = {str(item.service_id): item for item in body.selections}
    current = body.start
    assigned = []
    for step in estimate["steps"]:
        choice = selections.get(step["service_id"]) or PackageSelection(
            service_id=step["service_id"]
        )
        if current >= body.end:
            return {"preliminary": True, "steps": []}
        result = candidate_list(
            CandidateInput(
                branch_id=body.branch_id, start=current, end=body.end, **choice.model_dump()
            ),
            db,
            ctx,
        )
        selected = min(
            result["items"], key=lambda item: (item["end"], item["start"], item["id"]), default=None
        )
        if not selected:
            return {"preliminary": True, "steps": []}
        assigned.append({"service_id": step["service_id"], **selected})
        current = selected["end"]
    return {"preliminary": True, "steps": assigned, "price_minor": estimate["price_minor"]}
