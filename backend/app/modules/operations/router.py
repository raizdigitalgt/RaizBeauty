from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import ValidationError
from sqlalchemy import select

from app.dependencies.access import DB
from app.modules.audit.service import audit
from app.modules.operations import models as m
from app.modules.operations import schemas as s
from app.modules.operations.service import (
    access_view,
    all_branches,
    authorize,
    distinct,
    estimate,
    get_branch,
    half_up,
    normalize_phone,
    offer_for,
    page_rows,
    persist,
    query_rows,
    record,
    require,
    validate_blocks,
    validate_dates,
    validate_employee,
    validate_media,
    validate_service,
    validate_shifts,
    view,
)
from app.shared.api import Page, required

router = APIRouter(prefix="/tenant", tags=["Operación del salón"])
Pagination = Annotated[Page, Depends()]


def validate(db, ctx, model, body, previous=None):
    from app.modules.operations.references import apply_references

    apply_references(db, ctx, body, previous)
    if model is m.Service:
        validate_service(db, ctx, body)
    elif model is m.Employee:
        validate_employee(db, ctx, body)
    elif model is m.Addon:
        distinct(body.branches)
        distinct(body.variant_codes)
        distinct([(value.material_id, value.variant_code) for value in body.materials])
        if body.materials:
            require(db, ctx, "services.materials.manage")
        for component in body.materials:
            record(db, ctx.id, m.Material, component.material_id)
        for branch in body.branches:
            get_branch(db, ctx, branch)
    elif model is m.Category and body.image_id:
        validate_media(db, ctx.id, body.image_id)
    elif model is m.Package:
        distinct([v.service_id for v in body.items])
        distinct(body.branches)
        for entry in body.items:
            row = record(db, ctx.id, m.Service, entry.service_id, ctx)
            if not set(entry.variant_codes).issubset(
                {variant["code"] for variant in row.data["variants"]}
            ):
                raise HTTPException(422, "Una variante no pertenece al servicio del paquete.")
        for branch in body.branches:
            get_branch(db, ctx, branch)
        if body.image_id:
            validate_media(db, ctx.id, body.image_id)
    elif model is m.Resource:
        get_branch(db, ctx, body.branch_id)
        if len(body.resource_type) < 2:
            raise HTTPException(422, "Selecciona o indica el tipo de recurso.")
        distinct(body.service_ids)
        for identifier in body.service_ids:
            record(db, ctx.id, m.Service, identifier, ctx)
        validate_shifts(body.shifts)
        validate_blocks(body.blocks)
        if body.image_id:
            validate_media(db, ctx.id, body.image_id)
    elif model is m.Customer:
        if body.branch_id:
            get_branch(db, ctx, body.branch_id)
        elif not ctx.membership.all_branches:
            raise HTTPException(422, "Selecciona una sucursal autorizada.")
        if body.specialist_id:
            employee = record(db, ctx.id, m.Employee, body.specialist_id, ctx)
            if not employee.data["specialist"] or (
                body.branch_id and str(body.branch_id) not in employee.data["branches"]
            ):
                raise HTTPException(422, "El especialista no está asignado a la sucursal.")
        if body.birth_date and body.birth_date > date.today():
            raise HTTPException(422, "La fecha de nacimiento debe estar en el pasado.")
        body.phone = normalize_phone(body.phone)
        body.alternate_phone = normalize_phone(body.alternate_phone)
        if body.email:
            body.email = body.email.casefold()
    elif model is m.Commission:
        validate_dates(body.valid_from, body.valid_until)
        if body.kind in {"GROSS", "NET"} and body.amount > 10000:
            raise HTTPException(422, "El porcentaje supera el 100 %.")
        if body.service_id:
            record(db, ctx.id, m.Service, body.service_id, ctx)
        if body.employee_id:
            item = record(db, ctx.id, m.Employee, body.employee_id, ctx)
            if not item.data["specialist"]:
                raise HTTPException(422, "Selecciona un especialista.")
    elif model is m.Policy:
        if body.name in {"booking", "finance"} or body.name.startswith("branch:"):
            raise HTTPException(422, "Usa otro nombre para la plantilla.")
        validate_shifts(body.shifts)


def set_fields(row, body):
    values = body.model_dump(mode="json")
    for key in ("code", "name", "state", "branch_id", "membership_id"):
        if key in values and key in row.__table__.columns:
            setattr(row, key, values.pop(key))
    row.data = values
    return row


def parse(schema, data):
    try:
        return schema.model_validate(data)
    except ValidationError:
        raise HTTPException(
            422, "Revisa los campos, formatos y valores de la configuración."
        ) from None


def update_fields(db, ctx, request, row, schema, changes):
    from app.modules.appointments.guards import check_changed_record

    data = {key: value for key, value in view(row).items() if key in schema.model_fields}
    data.update(changes)
    body = parse(schema, data)
    validate(db, ctx, type(row), body, row.data)
    set_fields(row, body)
    check_changed_record(db, row, changes.keys())
    return view(persist(db, ctx, request, row, "operations.updated"))


def service_permissions(db, ctx, fields, old=None):
    checks = {
        "prices.manage": {"price_minor", "price_type", "deposit_type", "deposit", "offers"},
        "variants.manage": {"variants"},
        "addons.manage": {"addon_ids"},
        "materials.manage": {"materials"},
    }
    for permission, keys in checks.items():
        if any(key in fields and fields[key] != (old or {}).get(key) for key in keys):
            require(db, ctx, "services." + permission)


def assignment_permissions(db, ctx, items):
    payload = [item if isinstance(item, dict) else item.model_dump() for item in items]
    if any(item.get("price_minor") is not None for item in payload):
        require(db, ctx, "services.prices.manage")
    if any(item.get("commission_bps") is not None for item in payload):
        require(db, ctx, "commissions.rules.manage")


def CRUD(path, model, schema, read, create, edit=None, *, tenant_wide=False):
    prefix = "/" + path
    edit = edit or create

    @router.get(prefix, name="listar_" + path)
    def list_records(
        db: DB,
        page: Pagination,
        q: Annotated[str, Query(max_length=100)] = "",
        state: str = "",
        category_id: UUID | None = None,
        branch_id: UUID | None = None,
        specialist_id: UUID | None = None,
        origin_id: UUID | None = None,
        tag_id: UUID | None = None,
        context=authorize(read),
    ):
        rows = query_rows(db, context, model)
        if path == "schedule-templates":
            rows = [
                row
                for row in rows
                if row.name not in {"booking", "finance"} and not row.name.startswith("branch:")
            ]
        if branch_id:
            get_branch(db, context, branch_id)
        assigned = None
        if model is m.Service and specialist_id:
            person = record(db, context.id, m.Employee, specialist_id, context)
            assigned = {
                item["service_id"] for item in person.data["assignments"] if item["enabled"]
            }
        if path == "specialists":
            rows = [row for row in rows if row.data["specialist"]]
        if q:
            rows = [
                row
                for row in rows
                if any(
                    q.casefold() in str(value or "").casefold()
                    for value in (
                        row.name,
                        getattr(row, "code", ""),
                        row.data.get("phone"),
                        row.data.get("email"),
                        row.data.get("family_name"),
                    )
                )
            ]
        return page_rows(
            [
                row
                for row in rows
                if (not state or row.state == state)
                and (not origin_id or row.data.get("origin_id") == str(origin_id))
                and (not tag_id or str(tag_id) in row.data.get("tag_ids", []))
                and (not category_id or row.data.get("category_id") == str(category_id))
                and (assigned is None or row.id in assigned)
                and (
                    not branch_id
                    or (
                        model is m.Service
                        and any(
                            item["branch_id"] == str(branch_id) and item["enabled"]
                            for item in row.data["offers"]
                        )
                    )
                    or (model is m.Service and not row.data["offers"])
                    or getattr(row, "branch_id", None) == str(branch_id)
                    or row.data.get("branch_id") == str(branch_id)
                    or str(branch_id) in row.data.get("branches", [])
                )
            ],
            page,
            lambda row: access_view(db, context, row),
        )

    @router.get(prefix + "/{identifier:uuid}", name="detalle_" + path)
    def detail(identifier: UUID, db: DB, context=authorize(read)):
        row = record(db, context.id, model, identifier, context)
        if path == "specialists" and not row.data["specialist"]:
            raise HTTPException(404, "Especialista no disponible.")
        if path == "schedule-templates" and (
            row.name in {"booking", "finance"} or row.name.startswith("branch:")
        ):
            raise HTTPException(404, "Plantilla no disponible.")
        return access_view(db, context, row)

    @router.post(prefix, status_code=201, name="crear_" + path)
    def create_record(body: schema, db: DB, request: Request, context=authorize(create)):
        if tenant_wide:
            all_branches(context)
        if model is m.Service:
            service_permissions(db, context, body.model_dump(mode="json", exclude_defaults=True))
        if model is m.Employee:
            if path == "specialists":
                body.specialist = True
            assignment_permissions(db, context, body.assignments)
            for action, used in (
                ("specialists.manage", body.specialist or body.assignments),
                ("schedules.manage", body.shifts),
                ("absences.manage", body.absences),
            ):
                if used:
                    require(db, context, action)
        if model is m.Customer and body.state == "ARCHIVED":
            require(db, context, "customers.archive")
        if model is m.Service and body.state == "ARCHIVED":
            require(db, context, "services.archive")
        validate(db, context, model, body)
        return view(
            persist(
                db,
                context,
                request,
                set_fields(model(tenant_id=context.id), body),
                "operations.created",
            )
        )

    @router.patch(prefix + "/{identifier:uuid}", name="editar_" + path)
    def edit_record(
        identifier: UUID, body: dict, db: DB, request: Request, context=authorize(edit)
    ):
        if tenant_wide:
            all_branches(context)
        row = record(db, context.id, model, identifier, context)
        if path == "schedule-templates" and (
            row.name in {"booking", "finance"} or row.name.startswith("branch:")
        ):
            raise HTTPException(404, "Plantilla no disponible.")
        if model is m.Service:
            service_permissions(db, context, body, row.data)
        if model is m.Employee:
            if "assignments" in body and isinstance(body["assignments"], list):
                assignment_permissions(
                    db, context, [item for item in body["assignments"] if isinstance(item, dict)]
                )
            for action, fields in (
                (
                    "specialists.manage",
                    {"specialist", "assignments", "public", "accepts_public", "specialties"},
                ),
                ("schedules.manage", {"shifts"}),
                ("absences.manage", {"absences"}),
            ):
                if any(key in body and body[key] != row.data.get(key) for key in fields):
                    require(db, context, action)
        if body.get("state") == "ARCHIVED":
            if model is m.Service:
                require(db, context, "services.archive")
            if model is m.Customer:
                require(db, context, "customers.archive")
        if model is m.Customer and row.data.get("merged_into"):
            raise HTTPException(409, "Selecciona el expediente de destino de la fusión.")
        return update_fields(db, context, request, row, schema, body)


CRUD(
    "service-categories",
    m.Category,
    s.CategoryInput,
    "services.view",
    "services.categories.manage",
    tenant_wide=True,
)
CRUD(
    "services",
    m.Service,
    s.ServiceInput,
    "services.view",
    "services.create",
    "services.update",
    tenant_wide=True,
)
CRUD(
    "service-addons",
    m.Addon,
    s.AddonInput,
    "services.view",
    "services.addons.manage",
    tenant_wide=True,
)
CRUD(
    "service-packages",
    m.Package,
    s.PackageInput,
    "services.view",
    "services.packages.manage",
    tenant_wide=True,
)
CRUD("employees", m.Employee, s.EmployeeInput, "employees.view", "employees.manage")
CRUD("specialists", m.Employee, s.EmployeeInput, "specialists.view", "specialists.manage")
CRUD(
    "customers",
    m.Customer,
    s.CustomerInput,
    "customers.view",
    "customers.create",
    "customers.update",
)
CRUD("resources", m.Resource, s.ResourceInput, "resources.view", "resources.manage")
CRUD(
    "materials",
    m.Material,
    s.MaterialInput,
    "services.materials.manage",
    "services.materials.manage",
    tenant_wide=True,
)
CRUD(
    "commission-rules",
    m.Commission,
    s.CommissionInput,
    "commissions.rules.manage",
    "commissions.rules.manage",
    tenant_wide=True,
)
CRUD(
    "schedule-templates",
    m.Policy,
    s.ScheduleTemplate,
    "schedules.view",
    "schedules.manage",
    tenant_wide=True,
)


@router.post("/services/{identifier}/duplicate", status_code=201)
def duplicate(
    identifier: UUID,
    body: s.CopyService,
    db: DB,
    request: Request,
    ctx=authorize("services.create"),
):
    all_branches(ctx)
    row = record(db, ctx.id, m.Service, identifier, ctx)
    values = {key: value for key, value in view(row).items() if key in s.ServiceInput.model_fields}
    service_permissions(db, ctx, values)
    data = parse(
        s.ServiceInput, values | body.model_dump() | {"state": "INACTIVE", "public": False}
    )
    return view(
        persist(
            db, ctx, request, set_fields(m.Service(tenant_id=ctx.id), data), "operations.duplicated"
        )
    )


def archive_row(db, ctx, request, model, identifier):
    from app.modules.appointments.guards import check_changed_record

    row = record(db, ctx.id, model, identifier, ctx)
    row.state = "ARCHIVED"
    check_changed_record(db, row, {"state"})
    return view(persist(db, ctx, request, row, "operations.archived"))


@router.post("/services/{identifier}/archive")
def archive_service(identifier: UUID, db: DB, request: Request, ctx=authorize("services.archive")):
    all_branches(ctx)
    return archive_row(db, ctx, request, m.Service, identifier)


@router.post("/customers/{identifier}/archive")
def archive_customer(
    identifier: UUID, db: DB, request: Request, ctx=authorize("customers.archive")
):
    return archive_row(db, ctx, request, m.Customer, identifier)


@router.post("/services/{identifier}/variants", status_code=201)
def add_variant(
    identifier: UUID,
    body: s.Variant,
    db: DB,
    request: Request,
    ctx=authorize("services.variants.manage"),
):
    all_branches(ctx)
    row = record(db, ctx.id, m.Service, identifier, ctx)
    return update_fields(
        db,
        ctx,
        request,
        row,
        s.ServiceInput,
        {"variants": [*row.data["variants"], body.model_dump(mode="json")]},
    )


def collection(path, model, schema, key, element, read, manage, *, global_scope=False):
    @router.get(path, name="consultar_" + key + "_" + model.__tablename__)
    def get_items(identifier: UUID, db: DB, ctx=authorize(read)):
        row = record(db, ctx.id, model, identifier, ctx)
        return row.data[key]

    @router.put(path, name="actualizar_" + key + "_" + model.__tablename__)
    def replace_items(
        identifier: UUID, body: list[element], db: DB, request: Request, ctx=authorize(manage)
    ):
        if global_scope:
            all_branches(ctx)
        row = record(db, ctx.id, model, identifier, ctx)
        if model is m.Employee and key == "assignments":
            all_branches(ctx)
            assignment_permissions(db, ctx, body)
        data = update_fields(db, ctx, request, row, schema, {key: body})
        return data[key]


collection(
    "/services/{identifier}/variants",
    m.Service,
    s.ServiceInput,
    "variants",
    s.Variant,
    "services.view",
    "services.variants.manage",
    global_scope=True,
)
collection(
    "/services/{identifier}/addons",
    m.Service,
    s.ServiceInput,
    "addon_ids",
    UUID,
    "services.view",
    "services.addons.manage",
    global_scope=True,
)
collection(
    "/services/{identifier}/materials",
    m.Service,
    s.ServiceInput,
    "materials",
    s.MaterialLine,
    "services.materials.manage",
    "services.materials.manage",
    global_scope=True,
)
collection(
    "/specialists/{identifier}/services",
    m.Employee,
    s.EmployeeInput,
    "assignments",
    s.Assignment,
    "specialists.view",
    "specialists.manage",
)
collection(
    "/employees/{identifier}/schedules",
    m.Employee,
    s.EmployeeInput,
    "shifts",
    s.BranchShift,
    "schedules.view",
    "schedules.manage",
)
collection(
    "/employees/{identifier}/absences",
    m.Employee,
    s.EmployeeInput,
    "absences",
    s.Absence,
    "absences.manage",
    "absences.manage",
)
collection(
    "/resources/{identifier}/blocks",
    m.Resource,
    s.ResourceInput,
    "blocks",
    s.Block,
    "resources.view",
    "resources.manage",
)


@router.post("/employees/{identifier}/absences", status_code=201)
def add_absence(
    identifier: UUID, body: s.Absence, db: DB, request: Request, ctx=authorize("absences.manage")
):
    from app.modules.operations.references import apply_references

    apply_references(db, ctx, body)
    row = record(db, ctx.id, m.Employee, identifier, ctx)
    return update_fields(
        db, ctx, request, row, s.EmployeeInput, {"absences": [*row.data["absences"], body]}
    )


@router.post("/resources/{identifier}/blocks", status_code=201)
def add_resource_block(
    identifier: UUID, body: s.Block, db: DB, request: Request, ctx=authorize("resources.manage")
):
    row = record(db, ctx.id, m.Resource, identifier, ctx)
    return update_fields(
        db, ctx, request, row, s.ResourceInput, {"blocks": [*row.data["blocks"], body]}
    )


@router.post("/employees/{identifier}/apply-template")
def use_template(
    identifier: UUID,
    body: s.ApplyTemplate,
    db: DB,
    request: Request,
    ctx=authorize("schedules.manage"),
):
    row = record(db, ctx.id, m.Employee, identifier, ctx)
    template = record(db, ctx.id, m.Policy, body.template_id, ctx, active=True)
    if (
        template.name in {"booking", "finance"}
        or template.name.startswith("branch:")
        or not template.data.get("shifts")
    ):
        raise HTTPException(404, "Plantilla no disponible.")
    branch = get_branch(db, ctx, body.branch_id)
    shifts = [
        *row.data["shifts"],
        *[dict(item, branch_id=branch.id) for item in template.data["shifts"]],
    ]
    return update_fields(db, ctx, request, row, s.EmployeeInput, {"shifts": shifts})


@router.get("/services/{identifier}/specialists")
def service_specialists(identifier: UUID, db: DB, ctx=authorize("specialists.view")):
    require(db, ctx, "services.view")
    row = record(db, ctx.id, m.Service, identifier, ctx)
    return [
        {"id": worker.id, "name": worker.name, **entry}
        for worker in query_rows(db, ctx, m.Employee)
        if worker.state == "ACTIVE"
        for entry in worker.data["assignments"]
        if entry["service_id"] == row.id and entry["enabled"]
    ]


@router.put("/services/{identifier}/specialists")
def replace_service_specialists(
    identifier: UUID,
    body: list[s.ServiceSpecialist],
    db: DB,
    request: Request,
    ctx=authorize("specialists.manage"),
):
    all_branches(ctx)
    require(db, ctx, "services.view")
    service = record(db, ctx.id, m.Service, identifier, ctx)
    if len(body) > 100:
        raise HTTPException(422, "El máximo por operación es de cien especialistas.")
    distinct([value.employee_id for value in body])
    assignment_permissions(db, ctx, body)
    assignments = {}
    for entry in body:
        worker = record(db, ctx.id, m.Employee, entry.employee_id, ctx)
        assignments[worker.id] = entry.model_dump(
            mode="json", exclude={"employee_id", "service_id"}
        ) | {"service_id": service.id}
    for worker in query_rows(db, ctx, m.Employee):
        current = worker.data["assignments"]
        changes = [item for item in current if item["service_id"] != service.id]
        if worker.id in assignments:
            changes.append(assignments[worker.id])
        if current != changes:
            value = parse(
                s.EmployeeInput,
                {
                    key: val
                    for key, val in view(worker).items()
                    if key in s.EmployeeInput.model_fields
                }
                | {"assignments": changes},
            )
            validate_employee(db, ctx, value)
            set_fields(worker, value)
    audit(
        db,
        request,
        "operations.service_specialists_updated",
        "services",
        record=service.id,
        **ctx.audit_kwargs(),
    )
    db.commit()
    return service_specialists(identifier, db, ctx)


@router.patch("/services/{identifier}/specialists")
def edit_assignment_matrix(
    identifier: UUID,
    body: dict[UUID, bool],
    db: DB,
    request: Request,
    ctx=authorize("specialists.manage"),
):
    all_branches(ctx)
    require(db, ctx, "services.view")
    service = record(db, ctx.id, m.Service, identifier, ctx, active=True)
    if not body or len(body) > 100:
        raise HTTPException(422, "Selecciona de uno a cien especialistas.")
    for worker_id, enabled in body.items():
        worker = record(db, ctx.id, m.Employee, worker_id, ctx, active=True)
        if not worker.data["specialist"] or (
            enabled
            and not any(
                offer_for(service, branch) is not None for branch in worker.data["branches"]
            )
        ):
            raise HTTPException(422, "El especialista no tiene una sucursal compatible.")
        assignments = list(worker.data["assignments"])
        index = next(
            (i for i, item in enumerate(assignments) if item["service_id"] == service.id), None
        )
        if index is None and enabled:
            if len(assignments) >= 100:
                raise HTTPException(422, "El especialista supera cien asignaciones.")
            assignments.append(s.Assignment(service_id=service.id).model_dump(mode="json"))
        elif index is not None:
            assignments[index] = {**assignments[index], "enabled": enabled}
        worker.data = {**worker.data, "assignments": assignments}
    audit(
        db,
        request,
        "operations.assignment_matrix_changed",
        "services",
        record=service.id,
        **ctx.audit_kwargs(),
    )
    db.commit()
    return service_specialists(identifier, db, ctx)


def policy(db, tenant, name):
    return db.scalar(select(m.Policy).where(m.Policy.tenant_id == tenant, m.Policy.name == name))


def branch_hours(db, tenant, branch):
    entry = policy(db, tenant, "branch:" + str(branch))
    return entry.data if entry else s.BranchHours().model_dump(mode="json")


@router.get("/booking-settings")
def booking_settings(db: DB, ctx=authorize("booking_settings.manage")):
    entry = policy(db, ctx.id, "booking")
    return entry.data if entry else s.Booking().model_dump(mode="json")


@router.patch("/booking-settings")
def set_booking(body: dict, db: DB, request: Request, ctx=authorize("booking_settings.manage")):
    from app.modules.communications.service import TEMPLATES, render

    all_branches(ctx)
    entry = policy(db, ctx.id, "booking") or m.Policy(tenant_id=ctx.id, name="booking", data={})
    values = parse(s.Booking, entry.data | body)
    for code, (subject, content) in values.appointment_templates.items():
        if (
            not code.startswith("appointment_")
            or code not in TEMPLATES
            or not 1 <= len(subject) <= 160
            or not 1 <= len(content) <= 4000
        ):
            raise HTTPException(422, "Revisa el tipo y tamaño de la plantilla.")
        render(subject, {})
        render(content, {})
    if values.default_branch:
        get_branch(db, ctx, values.default_branch)
    pairs = set()
    for pair in values.parallel_services:
        get_branch(db, ctx, pair.branch_id)
        key = (pair.branch_id, frozenset(pair.service_ids))
        if len(key[1]) != 2 or key in pairs:
            raise HTTPException(422, "Cada regla requiere dos servicios distintos y una sucursal.")
        for identifier in pair.service_ids:
            record(db, ctx.id, m.Service, identifier, ctx, active=True)
        pairs.add(key)
    if values.minimum_hours > values.maximum_days * 24:
        raise HTTPException(422, "La anticipación mínima supera el plazo máximo.")
    if any(not 5 <= minutes <= 10080 for minutes in values.reminder_minutes) or (
        values.deposit_mode == "PERCENT" and values.deposit_amount > 10000
    ):
        raise HTTPException(
            422, "Revisa los intervalos de recordatorio y el porcentaje de anticipo."
        )
    entry.data = values.model_dump(mode="json")
    return persist(db, ctx, request, entry, "operations.booking_updated").data


@router.get("/branches/{identifier}/business-hours")
def get_hours(identifier: UUID, db: DB, ctx=authorize("branch_hours.manage")):
    branch = get_branch(db, ctx, identifier)
    return branch_hours(db, ctx.id, branch.id)


@router.put("/branches/{identifier}/business-hours")
def set_hours(
    identifier: UUID,
    body: s.BranchHours,
    db: DB,
    request: Request,
    ctx=authorize("branch_hours.manage"),
):
    from app.modules.appointments.guards import ensure_calendar_compatible

    branch = get_branch(db, ctx, identifier)
    validate_shifts(body.shifts)
    validate_blocks(body.closures)
    name = "branch:" + branch.id
    entry = policy(db, ctx.id, name) or m.Policy(tenant_id=ctx.id, name=name)
    entry.data = body.model_dump(mode="json")
    ensure_calendar_compatible(db, ctx.id, branch=branch, hours=entry.data)
    return persist(db, ctx, request, entry, "operations.branch_hours_updated").data


@router.post("/services/estimate")
def quote(body: s.Estimate, db: DB, ctx=authorize("services.view")):
    row = record(db, ctx.id, m.Service, body.service_id, ctx, active=True)
    get_branch(db, ctx, body.branch_id)
    return estimate(db, ctx.id, row, body.branch_id, body)


@router.get("/availability/specialists")
def available_specialists(db: DB, branch_id: UUID, ctx=authorize("schedules.view")):
    get_branch(db, ctx, branch_id)
    return [
        {"id": row.id, "name": row.data["professional_name"] or row.name}
        for row in query_rows(db, ctx, m.Employee)
        if row.state == "ACTIVE"
        and row.data["specialist"]
        and str(branch_id) in row.data["branches"]
    ]


@router.post("/availability/preview")
def availability(body: s.Preview, db: DB, ctx=authorize("schedules.view")):
    require(db, ctx, "services.view")
    staff = record(db, ctx.id, m.Employee, body.employee_id, ctx, active=True)
    branch = get_branch(db, ctx, body.branch_id)
    service = record(db, ctx.id, m.Service, body.service_id, ctx, active=True)
    from app.modules.operations.appointments_prep import assignment_for, base_windows

    assignment = required(assignment_for(staff, service, branch.id, body.variant_code, body.day))
    duration = estimate(db, ctx.id, service, branch.id, body, assignment)["total_minutes"]
    intervals = base_windows(db, ctx, staff, service, branch, body.day)
    return {
        "preliminary": True,
        "timezone": branch.timezone,
        "duration_minutes": duration,
        "intervals": [
            {"start": start, "end": end}
            for start, end in sorted(intervals)
            if end - start >= timedelta(minutes=duration)
        ],
    }


@router.get("/services/{identifier}/material-estimate")
def material_cost(
    identifier: UUID,
    db: DB,
    variant_code: str | None = None,
    ctx=authorize("services.materials.manage"),
):
    row = record(db, ctx.id, m.Service, identifier, ctx)
    if variant_code and variant_code not in {entry["code"] for entry in row.data["variants"]}:
        raise HTTPException(404, "Variante no disponible.")
    lines = {}
    for entry in sorted(row.data["materials"], key=lambda item: bool(item["variant_code"])):
        if entry["variant_code"] not in {variant_code, None}:
            continue
        item = record(db, ctx.id, m.Material, entry["material_id"])
        amount = (
            Decimal(
                item.data["cost_minor"] * entry["quantity_milli"] * (10000 + entry["waste_bps"])
            )
            / 10**7
        )
        lines[item.id] = {
            **entry,
            "unit": item.data["unit"],
            "name": item.name,
            "cost_minor": half_up(amount),
        }
    return {
        "items": list(lines.values()),
        "cost_minor": sum(item["cost_minor"] for item in lines.values()),
    }


@router.post("/commission-rules/preview")
def calculate_commission(
    body: s.CommissionPreview, db: DB, ctx=authorize("commissions.rules.manage")
):
    all_branches(ctx)
    service = record(db, ctx.id, m.Service, body.service_id, ctx)
    worker = record(db, ctx.id, m.Employee, body.employee_id, ctx)
    day = body.day.isoformat()
    rows = [
        item
        for item in query_rows(db, ctx, m.Commission)
        if item.state == "ACTIVE"
        and item.data["service_id"] in {None, service.id}
        and item.data["employee_id"] in {None, worker.id}
        and (item.data["valid_from"] or "") <= day <= (item.data["valid_until"] or "9999")
    ]
    selected = max(
        rows,
        key=lambda item: (
            2 * bool(item.data["employee_id"]) + bool(item.data["service_id"]),
            item.data["valid_from"] or "",
            item.created_at,
            item.id,
        ),
        default=None,
    )
    amount = 0
    if selected:
        kind = selected.data["kind"]
        amount = selected.data["amount"]
        if kind in {"GROSS", "NET"}:
            base = body.gross_minor if kind == "GROSS" else body.net_minor
            if base is None:
                raise HTTPException(422, "Indica la base neta de la comisión.")
            amount = half_up(Decimal(base * amount) / 10000)
        elif kind == "NONE":
            amount = 0
    return {"estimated": True, "amount_minor": amount, "rule_id": selected.id if selected else None}
