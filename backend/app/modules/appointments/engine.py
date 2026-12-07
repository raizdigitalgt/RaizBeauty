from collections import defaultdict
from datetime import UTC, timedelta
from decimal import Decimal
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import and_, or_, select

from app.database.base import utcnow
from app.modules.appointments import models as a
from app.modules.appointments.schemas import Choice
from app.modules.operations import models as m
from app.modules.operations.appointments_prep import (
    assignment_for,
    calculation,
    covers,
    matches_type,
    opening_windows,
    requirements,
    station_windows,
    worker_windows,
)
from app.modules.operations.router import policy
from app.modules.operations.service import half_up, offer_for, record


def conflict():
    return HTTPException(
        409, "El horario ya no está disponible. Revisa la compatibilidad o selecciona otra hora."
    )


def active_allocations(db, tenant, start, end, *, appointment=None, hold=None):
    now = utcnow()
    query = (
        select(a.Allocation)
        .outerjoin(a.Hold, a.Hold.id == a.Allocation.hold_id)
        .outerjoin(a.Appointment, a.Appointment.id == a.Allocation.appointment_id)
        .where(
            a.Allocation.tenant_id == tenant,
            a.Allocation.start < end,
            a.Allocation.end > start,
            a.Allocation.released.is_(False),
            or_(
                and_(
                    a.Allocation.appointment_id.is_not(None),
                    or_(a.Appointment.expires_at.is_(None), a.Appointment.expires_at > now),
                ),
                and_(a.Hold.status == "ACTIVE", a.Hold.expires_at > now),
            ),
        )
    )
    if appointment:
        query = query.where(
            or_(a.Allocation.appointment_id.is_(None), a.Allocation.appointment_id != appointment)
        )
    if hold:
        query = query.where(or_(a.Allocation.hold_id.is_(None), a.Allocation.hold_id != hold))
    return db.scalars(query)


def peak_load(allocations, start, end):
    changes = defaultdict(int)
    for item in allocations:
        if item.start < end and start < item.end:
            changes[max(item.start, start)] += item.quantity
            changes[min(item.end, end)] -= item.quantity
    current = peak = 0
    for point in sorted(changes):
        current += changes[point]
        peak = max(peak, current)
    return peak


def distribute(stations, capacity, needs):
    taken = defaultdict(int)
    ordered = sorted(
        needs,
        key=lambda need: (
            need["optional"],
            not need.get("resource_id"),
            not need.get("resource_type_id"),
        ),
    )
    for need in ordered:
        remaining = need["quantity"]
        for station in stations:
            compatible = (
                station.id == need["resource_id"]
                if need.get("resource_id")
                else matches_type(station, need)
            )
            if compatible and remaining:
                amount = min(remaining, capacity[station.id] - taken[station.id])
                taken[station.id] += amount
                remaining -= amount
        if remaining and not need["optional"]:
            return None
    return [{"resource_id": key, "quantity": value} for key, value in taken.items() if value]


def steps_for(db, tenant, branch, selection, public):
    package = None
    choices = selection.services
    if selection.package_id:
        package = record(db, tenant, m.Package, selection.package_id, active=True)
        if public and not package.data.get("public"):
            raise HTTPException(404, "Paquete no disponible.")
        if package.data["branches"] and branch.id not in package.data["branches"]:
            raise conflict()
        overrides = {str(choice.service_id): choice for choice in choices}
        items = package.data["items"]
        if len(choices) != len(overrides) or set(overrides) - {
            item["service_id"] for item in items
        }:
            raise HTTPException(422, "Revisa los servicios del paquete.")
        choices = []
        for item in items:
            choice = overrides.get(item["service_id"]) or Choice(service_id=item["service_id"])
            if choice.offset_minutes is not None:
                raise HTTPException(422, "El paquete conserva su orden secuencial.")
            if item["variant_codes"] and choice.variant_code not in item["variant_codes"]:
                raise HTTPException(422, "Selecciona una variante autorizada del paquete.")
            choices.append(choice)
    rows = []
    for choice in choices:
        service = record(db, tenant, m.Service, choice.service_id, active=True)
        if public and not (
            service.data.get("public")
            and record(db, tenant, m.Category, service.data["category_id"], active=True)
        ):
            raise HTTPException(404, "Servicio no disponible.")
        if offer_for(service, branch.id) is None:
            raise conflict()
        calculation(db, SimpleNamespace(id=tenant), service, branch, choice)
        rows.append((service, choice))
    if not rows:
        raise HTTPException(422, "El paquete no contiene servicios.")
    return package, rows


class ReservationEngine:
    def __init__(
        self,
        db,
        tenant,
        branch,
        selection,
        end,
        *,
        public=False,
        appointment=None,
        hold=None,
        historical_minutes=None,
    ):
        self.db, self.tenant, self.branch = db, tenant, branch
        self.zone = ZoneInfo(branch.timezone)
        self.start = selection.start.astimezone(UTC)
        self.end = end.astimezone(UTC)
        self.historical_minutes = historical_minutes or []
        self.package, self.steps = steps_for(db, tenant, branch, selection, public)
        if self.historical_minutes and len(self.historical_minutes) != len(self.steps):
            raise HTTPException(409, "La composición del paquete ha cambiado.")
        self.workers = [
            row
            for row in db.scalars(
                select(m.Employee)
                .where(m.Employee.tenant_id == tenant, m.Employee.state == "ACTIVE")
                .order_by(m.Employee.name, m.Employee.id)
            )
            if row.data["specialist"]
            and branch.id in row.data["branches"]
            and (not public or (row.data.get("public") and row.data.get("accepts_public")))
        ]
        self.stations = list(
            db.scalars(
                select(m.Resource)
                .where(
                    m.Resource.tenant_id == tenant,
                    m.Resource.branch_id == branch.id,
                    m.Resource.state == "ACTIVE",
                )
                .order_by(m.Resource.id)
            )
        )
        self.occupied = defaultdict(list)
        for item in active_allocations(
            db, tenant, self.start, self.end, appointment=appointment, hold=hold
        ):
            self.occupied[item.specialist_id or item.resource_id].append(item)
        rules = policy(db, tenant, "booking")
        strategy = rules.data.get("specialist_strategy") if rules else None
        if strategy == "PRIORITY":
            self.workers.sort(key=lambda row: -row.data.get("booking_priority", 0))
        elif strategy == "LOWEST_LOAD":
            self.workers.sort(
                key=lambda row: len(
                    {item.appointment_id for item in self.occupied[row.id] if item.appointment_id}
                )
            )
        self.days = {}
        self.worker_hours = {}
        self.station_hours = {}
        self.calculations = {}
        self.parallel = {
            frozenset(item["service_ids"])
            for item in (rules.data.get("parallel_services", []) if rules else [])
            if item["branch_id"] == branch.id
        }
        self.explicit = any(choice.offset_minutes is not None for _, choice in self.steps)
        if self.explicit and public and not (rules and rules.data.get("public_parallel")):
            raise HTTPException(422, "El portal ofrece servicios secuenciales.")
        first = self.steps[0][1].offset_minutes
        if first not in {None, 0}:
            raise HTTPException(422, "El primer servicio debe comenzar con la visita.")

    def schedule(self, cache, row, days, compute):
        for day in days:
            if day not in self.days:
                self.days[day] = opening_windows(self.db, self.tenant, self.branch, day)
            key = row.id, day
            if key not in cache:
                cache[key] = compute(row, self.branch, day, self.days[day])
        return [interval for day in days for interval in cache[row.id, day]]

    def candidates(self, service, choice, start, index, assigned):
        day = start.astimezone(self.zone).date()
        choice_id = str(choice.specialist_id) if choice.specialist_id else None
        needs = requirements(service, self.branch.id)
        for worker in self.workers:
            if choice_id and choice_id != worker.id:
                continue
            assignment = assignment_for(worker, service, self.branch.id, choice.variant_code, day)
            if assignment is None:
                continue
            key = service.id, choice.model_dump_json(), worker.id, day
            if key not in self.calculations:
                self.calculations[key] = calculation(
                    self.db,
                    SimpleNamespace(id=self.tenant),
                    service,
                    self.branch,
                    choice,
                    worker,
                    assignment,
                )
            estimate = self.calculations[key]
            if self.historical_minutes:
                duration, preparation, cleanup = self.historical_minutes[index]
            else:
                duration, preparation, cleanup = (
                    estimate[key] for key in ("duration", "preparation", "cleanup")
                )
            finish = start + timedelta(minutes=duration + preparation + cleanup)
            overlaps = [step for step in assigned if step["start"] < finish and start < step["end"]]
            if (
                finish > self.end
                or peak_load(self.occupied[worker.id], start, finish)
                or any(
                    step["specialist_id"] == worker.id
                    or frozenset((step["service_id"], service.id)) not in self.parallel
                    for step in overlaps
                )
            ):
                continue
            last = (finish - timedelta(microseconds=1)).astimezone(self.zone).date()
            days = [day + timedelta(days=index) for index in range((last - day).days + 1)]
            if any(
                assignment_for(worker, service, self.branch.id, choice.variant_code, value)
                != assignment
                for value in days[1:]
            ):
                continue
            if not covers(
                self.schedule(self.worker_hours, worker, days, worker_windows), start, finish
            ):
                continue
            for resources in self.resource_choices(service, start, finish, days, needs, overlaps):
                deposit = service.data.get("deposit", 0)
                if service.data.get("deposit_type") == "PERCENT":
                    deposit = half_up(Decimal(estimate["price_minor"] * deposit) / 10000)
                yield {
                    "service_id": service.id,
                    "service_name": service.name,
                    "category_id": service.data["category_id"],
                    "specialist_id": worker.id,
                    "specialist_name": worker.data["professional_name"] or worker.name,
                    "variant_code": choice.variant_code,
                    "offset_minutes": choice.offset_minutes,
                    "start": start,
                    "end": finish,
                    "price_minor": estimate["price_minor"],
                    "price_type": estimate["price_type"],
                    "duration": duration,
                    "preparation": preparation,
                    "cleanup": cleanup,
                    "addons": estimate["breakdown"][1:],
                    "resources": resources,
                    "deposit_minor": deposit,
                }

    def resource_choices(self, service, start, end, days, needs, assigned):
        if not needs:
            yield []
            return
        stations = [
            row
            for row in self.stations
            if row.data["operational_status"] == "AVAILABLE"
            and (not row.data.get("service_ids") or service.id in row.data["service_ids"])
            and covers(self.schedule(self.station_hours, row, days, station_windows), start, end)
        ]
        proposed = defaultdict(list)
        for step in assigned:
            for resource in step["resources"]:
                proposed[resource["resource_id"]].append(
                    SimpleNamespace(
                        start=step["start"],
                        end=step["end"],
                        quantity=resource["quantity"],
                    )
                )
        capacity = {
            row.id: max(
                0,
                row.data["capacity"]
                - peak_load(
                    [*self.occupied[row.id], *proposed[row.id]],
                    start,
                    end,
                ),
            )
            for row in stations
        }
        seen = set()
        for rotation in range(min(len(stations), 12) if self.explicit and stations else 1):
            order = stations[rotation:] + stations[:rotation]
            result = distribute(order, capacity, needs)
            if result is not None:
                signature = tuple(
                    sorted((item["resource_id"], item["quantity"]) for item in result)
                )
                if signature not in seen:
                    seen.add(signature)
                    yield result

    def at(self, start):
        failed = set()
        attempts = 0

        def solve(index, current, assigned):
            nonlocal attempts
            if index == len(self.steps):
                return assigned
            if (index, current) in failed or attempts >= 3000:
                return None
            service, choice = self.steps[index]
            begin = (
                current
                if choice.offset_minutes is None
                else start + timedelta(minutes=choice.offset_minutes)
            )
            if assigned and begin < assigned[-1]["start"]:
                return None
            for step in self.candidates(service, choice, begin, index, assigned):
                attempts += 1
                following = solve(index + 1, max(current, step["end"]), [*assigned, step])
                if following is not None:
                    return following
                if attempts >= 3000:
                    break
            if not self.explicit:
                failed.add((index, current))
            return None

        steps = solve(0, start, [])
        if steps is None:
            return None
        price = sum(step["price_minor"] for step in steps)
        if self.package:
            price = self.package.data["price_minor"] + sum(
                addon["price_minor"] for step in steps for addon in step["addons"]
            )
        return {
            "start": start,
            "end": max(step["end"] for step in steps),
            "work_minutes": sum(
                step["duration"] + step["preparation"] + step["cleanup"] for step in steps
            ),
            "price_minor": price,
            "deposit_minor": min(price, sum(step["deposit_minor"] for step in steps)),
            "steps": steps,
        }
