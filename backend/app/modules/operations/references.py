from enum import StrEnum
from uuid import UUID

from fastapi import HTTPException, Request

from app.dependencies.access import DB
from app.modules.operations import models as m
from app.modules.operations import schemas as s
from app.modules.operations.router import Pagination, parse, router
from app.modules.operations.service import all_branches, authorize, page_rows, persist, record, view


class Kind(StrEnum):
    JOB = "jobs"
    EMPLOYEE_TYPE = "employee-types"
    SPECIALTY = "specialties"
    ORIGIN = "customer-origins"
    TAG = "customer-tags"
    RESOURCE_TYPE = "resource-types"
    ABSENCE_TYPE = "absence-types"


class Entry(s.CategoryInput):
    code: s.Code
    image_id: None = None


def name_key(name):
    return " ".join(name.split()).casefold()


@router.get("/operational-catalogs/{kind}")
def list_entries(
    kind: Kind,
    db: DB,
    page: Pagination,
    active: bool = False,
    ctx=authorize("operational_catalogs.view"),
):
    query = ctx.query(m.Reference).where(m.Reference.kind == kind)
    if active:
        query = query.where(m.Reference.state == "ACTIVE")
    rows = sorted(db.scalars(query), key=lambda row: (row.data["order"], row.name_key))
    return page_rows(rows, page, lambda row: view(row, omit=("name_key",)))


def save_entry(db, ctx, request, row, value):
    row.name, row.name_key, row.state, row.code = (
        value.name,
        name_key(value.name),
        value.state,
        value.code,
    )
    row.data = value.model_dump(mode="json", include={"description", "color", "order"})
    return view(persist(db, ctx, request, row, "operations.catalog_saved"), omit=("name_key",))


@router.post("/operational-catalogs/{kind}", status_code=201)
def add_entry(
    kind: Kind, body: Entry, db: DB, request: Request, ctx=authorize("operational_catalogs.manage")
):
    all_branches(ctx)
    return save_entry(db, ctx, request, m.Reference(tenant_id=ctx.id, kind=kind), body)


@router.patch("/operational-catalogs/{kind}/{identifier}")
def edit_entry(
    kind: Kind,
    identifier: UUID,
    body: dict,
    db: DB,
    request: Request,
    ctx=authorize("operational_catalogs.manage"),
):
    all_branches(ctx)
    row = record(db, ctx.id, m.Reference, identifier)
    if row.kind != kind:
        raise HTTPException(404, "Registro no disponible.")
    payload = {key: value for key, value in view(row).items() if key in Entry.model_fields}
    return save_entry(db, ctx, request, row, parse(Entry, payload | body))


def apply_references(db, ctx, body, previous=None):
    previous = previous or {}
    mapping = {
        "job_id": (Kind.JOB, "position"),
        "employee_type_id": (Kind.EMPLOYEE_TYPE, "employee_type"),
        "specialty_ids": (Kind.SPECIALTY, "specialties"),
        "origin_id": (Kind.ORIGIN, "origin"),
        "tag_ids": (Kind.TAG, "tags"),
        "resource_type_id": (Kind.RESOURCE_TYPE, "resource_type"),
        "absence_type_id": (Kind.ABSENCE_TYPE, "kind"),
    }
    for field, (kind, label) in mapping.items():
        value = getattr(body, field, None)
        if not value:
            continue
        ids = value if isinstance(value, list) else [value]
        old = previous.get(field)
        old_ids = set(old if isinstance(old, list) else [old])
        if len(ids) != len(set(ids)):
            raise HTTPException(422, "El catálogo contiene referencias repetidas.")
        labels = []
        for identifier in ids:
            row = record(db, ctx.id, m.Reference, identifier)
            if row.kind != kind or (row.state != "ACTIVE" and str(identifier) not in old_ids):
                raise HTTPException(422, "El elemento de catálogo no está disponible.")
            labels.append(row.name)
        setattr(body, label, labels if isinstance(value, list) else labels[0])
