import re
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select

from app.dependencies.access import require_tenant
from app.modules.audit.service import audit
from app.modules.commercial.service import enforce_operation, model_view
from app.modules.operations import models as m
from app.modules.tenants.models import Branch, TenantMembership
from app.shared.api import required


def authorize(area):
    return require_tenant("tenant." + area)


def require(db, context, action):
    key = "tenant." + action
    if key not in context.permissions:
        raise HTTPException(403, "No tienes permiso para esta operación.")
    enforce_operation(db, context.id, key)


def all_branches(context):
    if not context.membership.all_branches:
        raise HTTPException(403, "Esta operación requiere alcance de todo el negocio.")


def branch_ids(context):
    return {entry.id for entry in context.branches}


def get_branch(db, context, identifier):
    return required(
        db.scalar(
            select(Branch).where(
                Branch.tenant_id == context.id,
                Branch.id == str(identifier),
                Branch.id.in_(branch_ids(context)),
            )
        )
    )


def visible(context, row):
    if context.membership.all_branches:
        return True
    allowed = branch_ids(context)
    if isinstance(row, m.Resource):
        return row.branch_id in allowed
    if isinstance(row, m.Employee):
        return set(row.data.get("branches", [])).issubset(allowed)
    if isinstance(row, m.Customer):
        return row.data.get("branch_id") in allowed
    if isinstance(row, m.Service):
        return any(
            offer["branch_id"] in allowed and offer["enabled"]
            for offer in row.data.get("offers", [])
        ) or not row.data.get("offers")
    if isinstance(row, m.Package):
        return bool(set(row.data.get("branches", [])) & allowed) or not row.data.get("branches")
    return not isinstance(row, (m.Commission, m.MediaAsset, m.MediaFolder, m.Gallery))


def access_view(db, context, row):
    hidden = set()
    if isinstance(row, m.Employee):
        if "tenant.employees.manage" not in context.permissions:
            hidden.update({"membership_id", "email", "phone", "notes", "hired_on"})
        if "tenant.absences.manage" not in context.permissions:
            hidden.add("absences")
        if "tenant.schedules.view" not in context.permissions:
            hidden.add("shifts")
    if isinstance(row, m.Service):
        try:
            require(db, context, "services.materials.manage")
        except HTTPException:
            hidden.add("materials")
    data = view(row, omit=hidden)
    if isinstance(row, m.Service) and not context.membership.all_branches:
        data["offers"] = [
            offer for offer in data["offers"] if offer["branch_id"] in branch_ids(context)
        ]
    return data


def record(db, tenant_id, model, identifier, context=None, *, active=False):
    row = required(
        db.scalar(select(model).where(model.tenant_id == tenant_id, model.id == str(identifier)))
    )
    if (context and not visible(context, row)) or (active and row.state != "ACTIVE"):
        raise HTTPException(404, "Registro no disponible.")
    return row


def view(row, *, omit=()):
    columns = model_view(row, "data", *omit)
    return {**columns, **{key: value for key, value in row.data.items() if key not in omit}}


def query_rows(db, context, model):
    return [
        row
        for row in db.scalars(context.query(model).order_by(model.name, model.id))
        if visible(context, row)
    ]


def page_rows(rows, page, serializer=view):
    start = (page.page - 1) * page.size
    return {
        "items": [serializer(row) for row in rows[start : start + page.size]],
        "total": len(rows),
        "page": page.page,
        "size": page.size,
    }


def persist(db, context, request, row, action):
    from app.modules.appointments.realtime import signal

    db.add(row)
    db.flush()
    audit(db, request, action, row.__tablename__, record=row.id, **context.audit_kwargs())
    if isinstance(row, (m.Employee, m.Resource, m.Policy, m.Service)):
        signal(db, context.id, getattr(row, "branch_id", None), "availability.changed")
    db.commit()
    return row


def distinct(values):
    if len(values) != len(set(values)):
        raise HTTPException(422, "Hay elementos repetidos en la configuración.")


def validate_dates(start, end):
    if start and end and start > end:
        raise HTTPException(422, "La vigencia final debe ser posterior o igual al inicio.")


def validate_blocks(blocks):
    for block in blocks:
        if block.start >= block.end:
            raise HTTPException(422, "El fin del bloqueo debe ser posterior al inicio.")


def validate_shifts(shifts, zones=None):
    for index, shift in enumerate(shifts):
        validate_dates(shift.valid_from, shift.valid_until)
        end = time.max if shift.end == time.min and shift.start != time.min else shift.end
        if shift.start.tzinfo or shift.end.tzinfo or shift.start >= end:
            raise HTTPException(422, "Usa horas locales con un inicio anterior al fin.")
        previous = shift.start
        for pause in sorted(shift.breaks, key=lambda item: item.start.isoformat()):
            if (
                pause.start.tzinfo
                or pause.end.tzinfo
                or not previous <= pause.start < pause.end <= end
            ):
                raise HTTPException(
                    422, "Los descansos deben estar dentro del turno y sin superposición."
                )
            previous = pause.end
        for other in shifts[:index]:
            first = max(shift.valid_from or date.min, other.valid_from or date.min)
            last = min(shift.valid_until or date.max, other.valid_until or date.max)
            if first > last:
                continue
            if zones and zones[str(shift.branch_id)] != zones[str(other.branch_id)]:
                # Compare the repeating intervals using UTC across the next DST transition cycle.
                baseline = max(first, date.today()) if last >= date.today() else first
                if baseline == date.min:
                    baseline = date.today()
                first_day = baseline + timedelta(days=(shift.weekday - baseline.weekday()) % 7)
                for week in range(54):
                    day = first_day + timedelta(weeks=week)
                    if day > last:
                        break
                    for delta in (-1, 0, 1):
                        candidate = day + timedelta(days=delta)
                        if first <= candidate <= last and candidate.weekday() == other.weekday:
                            a = local_interval(
                                day, shift.start, shift.end, zones[str(shift.branch_id)]
                            )
                            b = local_interval(
                                candidate, other.start, other.end, zones[str(other.branch_id)]
                            )
                            if max(a[0], b[0]) < min(a[1], b[1]):
                                raise HTTPException(
                                    409, "Hay turnos simultáneos en distintas sucursales."
                                )
            elif shift.weekday == other.weekday and max(shift.start, other.start) < min(
                end, time.max if other.end == time.min and other.start != time.min else other.end
            ):
                raise HTTPException(409, "Los turnos se superponen.")


def validate_media(db, tenant, identifier, *, commercial=True):
    asset = record(db, tenant, m.MediaAsset, identifier, active=True)
    if commercial and asset.data["purpose"] != "COMMERCIAL":
        raise HTTPException(422, "Selecciona una imagen comercial.")
    return asset


def validate_service(db, ctx, body):
    record(db, ctx.id, m.Category, body.category_id)
    distinct([value.code for value in body.variants])
    distinct(body.addon_ids)
    distinct(body.image_ids)
    distinct([value.branch_id for value in body.offers])
    distinct([(value.material_id, value.variant_code) for value in body.materials])
    if not body.duration or (body.deposit_type == "PERCENT" and body.deposit > 10000):
        raise HTTPException(422, "Revisa la duración y el anticipo.")
    for row in body.variants:
        if row.duration == 0:
            raise HTTPException(422, "La duración de una variante debe ser positiva.")
    for reference in body.addon_ids:
        record(db, ctx.id, m.Addon, reference)
    for reference in body.image_ids:
        validate_media(db, ctx.id, reference)
    for offer in body.offers:
        get_branch(db, ctx, offer.branch_id)
        if offer.duration == 0:
            raise HTTPException(422, "La duración de sucursal debe ser positiva.")
        distinct(offer.resource_ids)
        for need in offer.requirements:
            if bool(need.resource_id) == bool(need.resource_type_id or need.resource_type):
                raise HTTPException(
                    422, "Selecciona un recurso o un tipo de recurso por requisito."
                )
            if need.resource_type_id:
                kind = record(db, ctx.id, m.Reference, need.resource_type_id)
                if kind.kind != "resource-types":
                    raise HTTPException(422, "Selecciona un tipo de recurso.")
            elif need.resource_type:
                normalized = " ".join(need.resource_type.split()).casefold()
                kind = db.scalar(
                    select(m.Reference).filter_by(
                        tenant_id=ctx.id,
                        kind="resource-types",
                        name_key=normalized,
                    )
                )
                if kind:
                    from uuid import UUID

                    need.resource_type_id = UUID(kind.id)
        for reference in [
            *offer.resource_ids,
            *(need.resource_id for need in offer.requirements if need.resource_id),
        ]:
            resource = record(db, ctx.id, m.Resource, reference, ctx)
            if resource.branch_id != str(offer.branch_id):
                raise HTTPException(422, "El recurso pertenece a otra sucursal.")
    for entry in body.materials:
        record(db, ctx.id, m.Material, entry.material_id)
        if entry.variant_code and entry.variant_code not in {item.code for item in body.variants}:
            raise HTTPException(422, "La variante del material no pertenece al servicio.")


def validate_employee(db, ctx, body):
    distinct(body.branches)
    branches = {
        str(identifier): get_branch(db, ctx, identifier).timezone for identifier in body.branches
    }
    if body.primary_branch and str(body.primary_branch) not in branches:
        raise HTTPException(422, "La sucursal principal debe estar asignada.")
    if body.membership_id:
        all_branches(ctx)
        required(
            db.scalar(
                ctx.query(TenantMembership).where(
                    TenantMembership.id == str(body.membership_id),
                    TenantMembership.active.is_(True),
                )
            )
        )
    for reference in body.image_ids:
        validate_media(db, ctx.id, reference)
    distinct([item.service_id for item in body.assignments])
    if body.assignments and not body.specialist:
        raise HTTPException(422, "El empleado requiere un perfil de especialista.")
    for item in body.assignments:
        validate_dates(item.starts_on, item.ends_on)
        service = record(db, ctx.id, m.Service, item.service_id, ctx)
        if not set(item.variants).issubset({v["code"] for v in service.data["variants"]}):
            raise HTTPException(422, "La variante no pertenece al servicio.")
        if not {str(v) for v in item.branches}.issubset(branches) or item.duration == 0:
            raise HTTPException(422, "Revisa las sucursales y la duración de la asignación.")
    validate_blocks(body.absences)
    if any(str(shift.branch_id) not in branches for shift in body.shifts) or any(
        entry.branch_id and str(entry.branch_id) not in branches for entry in body.absences
    ):
        raise HTTPException(422, "El empleado no está asignado a la sucursal.")
    validate_shifts(body.shifts, branches)


def normalize_phone(value):
    if not value:
        return ""
    digits = re.sub(r"[^0-9]", "", value)
    if not 8 <= len(digits) <= 15 or re.search(r"[^0-9+(). -]", value):
        raise HTTPException(422, "Ingresa un número telefónico válido.")
    return digits


def consent_active(db, tenant, customer_id, kind):
    entry = db.scalar(
        select(m.CustomerEntry)
        .where(
            m.CustomerEntry.tenant_id == tenant,
            m.CustomerEntry.customer_id == str(customer_id),
            m.CustomerEntry.kind == kind,
        )
        .order_by(m.CustomerEntry.created_at.desc(), m.CustomerEntry.id.desc())
        .limit(1)
    )
    return bool(entry and entry.data["granted"])


def offer_for(service, branch):
    offers = service.data.get("offers", [])
    offer = next((item for item in offers if item["branch_id"] == str(branch)), None)
    if offer is None:
        return {} if not offers else None
    return offer if offer["enabled"] else None


def estimate(db, tenant_id, service, branch, body, assignment=None):
    offer = offer_for(service, branch)
    if offer is None:
        raise HTTPException(409, "El servicio no está disponible en la sucursal.")
    data = service.data
    variant = {}
    if body.variant_code:
        variant = required(
            next(
                (
                    item
                    for item in data["variants"]
                    if item["code"] == body.variant_code and item["state"] == "ACTIVE"
                ),
                None,
            )
        )
    values = {
        key: next(
            value
            for value in ((assignment or {}).get(key), variant.get(key), offer.get(key), data[key])
            if value is not None
        )
        for key in ("price_minor", "duration", "preparation", "cleanup")
    }
    distinct([item.id for item in body.addons])
    for choice in body.addons:
        addon = record(db, tenant_id, m.Addon, choice.id, active=True)
        if (
            addon.id not in data["addon_ids"]
            or choice.quantity > addon.data["max_quantity"]
            or (addon.data.get("branches") and str(branch) not in addon.data["branches"])
            or (
                addon.data.get("variant_codes")
                and body.variant_code not in addon.data["variant_codes"]
            )
        ):
            raise HTTPException(422, "El complemento o su cantidad no están permitidos.")
        values["price_minor"] += addon.data["price_minor"] * choice.quantity
        values["duration"] += addon.data["duration"] * choice.quantity
    return {
        **values,
        "price_type": data["price_type"],
        "total_minutes": values["duration"] + values["preparation"] + values["cleanup"],
    }


def local_interval(day, start, end, timezone):
    zone = ZoneInfo(timezone)
    start = start if isinstance(start, time) else time.fromisoformat(start)
    end = end if isinstance(end, time) else time.fromisoformat(end)

    def instant(day, value):
        local = datetime.combine(day, value, zone)
        result = local.astimezone(UTC)
        if result.astimezone(zone).replace(tzinfo=None) != local.replace(tzinfo=None):
            raise HTTPException(
                422, "La hora local no existe ese día por un cambio de zona horaria."
            )
        alternative = local.replace(fold=1).astimezone(UTC)
        if alternative != result:
            raise HTTPException(422, "La hora local es ambigua ese día. Selecciona otra hora.")
        return result

    final_day = day + timedelta(days=1) if end == time.min and start != time.min else day
    return instant(day, start), instant(final_day, end)


def intersects(left, right):
    return [(max(a, c), min(b, d)) for a, b in left for c, d in right if max(a, c) < min(b, d)]


def remove_intervals(intervals, blocked):
    for start, end in blocked:
        remaining = []
        for a, b in intervals:
            if b <= start or a >= end:
                remaining.append((a, b))
            else:
                if a < start:
                    remaining.append((a, start))
                if end < b:
                    remaining.append((end, b))
        intervals = remaining
    return intervals


def weekly(shifts, day, zone):
    key = day.isoformat()
    intervals, pauses = [], []
    for shift in shifts:
        if shift["weekday"] == day.weekday() and (shift["valid_from"] or "") <= key <= (
            shift["valid_until"] or "9999"
        ):
            intervals.append(local_interval(day, shift["start"], shift["end"], zone))
            pauses.extend(
                local_interval(day, entry["start"], entry["end"], zone) for entry in shift["breaks"]
            )
    return remove_intervals(intervals, pauses)


def blockers(items):
    return [
        (datetime.fromisoformat(row["start"]), datetime.fromisoformat(row["end"]))
        for row in items
        if row["active"]
    ]


def half_up(amount):
    return int(Decimal(amount).quantize(Decimal(1), rounding=ROUND_HALF_UP))
