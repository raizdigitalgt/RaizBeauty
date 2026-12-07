from uuid import UUID

from fastapi import HTTPException, Request
from sqlalchemy import update

from app.dependencies.access import DB
from app.modules.audit.service import audit
from app.modules.operations import models as m
from app.modules.operations import schemas as s
from app.modules.operations.router import router
from app.modules.operations.service import (
    all_branches,
    authorize,
    consent_active,
    persist,
    query_rows,
    record,
    require,
    view,
)
from app.shared.documents import csv_export


@router.get("/customers/options")
def customer_options(db: DB, q: str = "", ctx=authorize("customers.view")):
    term = q.strip().casefold()[:100]
    digits = "".join(character for character in term if character.isdigit())
    rows = query_rows(db, ctx, m.Customer)
    return [
        {"id": row.id, "name": (row.name + " " + row.data["family_name"]).strip(), "code": row.code}
        for row in rows
        if row.state == "ACTIVE"
        and (
            not term
            or any(
                term in value.casefold()
                for value in (
                    row.name + " " + row.data["family_name"],
                    row.code,
                    row.data["email"] or "",
                )
            )
            or (
                digits
                and all(character.isdigit() or character in "-+(). " for character in term)
                and digits in row.data["phone"]
            )
        )
    ][:25]


@router.get("/customers/export")
def export_customers(db: DB, request: Request, ctx=authorize("customers.export")):
    rows = [
        [
            row.code,
            row.name,
            row.data["family_name"],
            row.data["phone"],
            row.data["email"] or "",
            row.state,
        ]
        for row in query_rows(db, ctx, m.Customer)
        if not row.data.get("merged_into")
    ]
    # Export auditing uses an explicit write route to keep GET requests side-effect free.
    return csv_export(
        ["Código", "Nombre", "Apellidos", "Teléfono", "Correo", "Estado"], rows, "clientes"
    )


@router.post("/customers/export")
def audited_export(db: DB, request: Request, ctx=authorize("customers.export")):
    result = export_customers(db, request, ctx)
    audit(db, request, "operations.customers_exported", "customers", **ctx.audit_kwargs())
    db.commit()
    return result


@router.get("/customers/{identifier}/duplicates")
def duplicates(identifier: UUID, db: DB, ctx=authorize("customers.view")):
    row = record(db, ctx.id, m.Customer, identifier, ctx)
    keys = ("phone", "email")
    return [
        {"id": other.id, "code": other.code, "name": other.name}
        for other in query_rows(db, ctx, m.Customer)
        if other.id != row.id
        and other.state == "ACTIVE"
        and any(row.data[key] and row.data[key] == other.data[key] for key in keys)
    ]


@router.post("/customers/merge")
def merge_customers(body: s.Merge, db: DB, request: Request, ctx=authorize("customers.merge")):
    all_branches(ctx)
    source = record(db, ctx.id, m.Customer, body.source_id, ctx, active=True)
    target = record(db, ctx.id, m.Customer, body.destination_id, ctx, active=True)
    if source.id == target.id:
        raise HTTPException(422, "Selecciona dos expedientes distintos.")
    if any(
        asset.data.get("customer_id") == source.id for asset in db.scalars(ctx.query(m.MediaAsset))
    ):
        raise HTTPException(409, "Resuelve los archivos privados del expediente antes de fusionar.")
    if db.scalar(
        ctx.query(m.CustomerEntry)
        .where(m.CustomerEntry.customer_id == source.id, m.CustomerEntry.kind != "NOTE")
        .limit(1)
    ):
        raise HTTPException(
            409, "Resuelve los consentimientos del expediente de origen antes de fusionar."
        )
    db.execute(
        update(m.CustomerEntry)
        .where(m.CustomerEntry.tenant_id == ctx.id, m.CustomerEntry.customer_id == source.id)
        .values(customer_id=target.id)
    )
    source.state = "ARCHIVED"
    source.data = {**source.data, "merged_into": target.id}
    audit(
        db,
        request,
        "operations.customer_merged",
        "customers",
        record=target.id,
        details={"source_id": source.id},
        **ctx.audit_kwargs(),
    )
    db.commit()
    return {"id": target.id, "archived_source": source.id}


def entries(db, ctx, identifier, *, notes):
    customer = record(db, ctx.id, m.Customer, identifier, ctx)
    query = ctx.query(m.CustomerEntry).where(m.CustomerEntry.customer_id == customer.id)
    query = query.where(m.CustomerEntry.kind == "NOTE" if notes else m.CustomerEntry.kind != "NOTE")
    rows = db.scalars(query.order_by(m.CustomerEntry.created_at.desc(), m.CustomerEntry.id.desc()))
    sensitive = "tenant.customers.sensitive.view" in ctx.permissions and consent_active(
        db, ctx.id, customer.id, "OPTIONAL_DATA"
    )
    return [view(row) for row in rows if not notes or not row.data["sensitive"] or sensitive]


@router.get("/customers/{identifier}/notes")
def customer_notes(identifier: UUID, db: DB, ctx=authorize("customers.view")):
    return entries(db, ctx, identifier, notes=True)


@router.post("/customers/{identifier}/notes", status_code=201)
def add_note(
    identifier: UUID,
    body: s.CustomerNote,
    db: DB,
    request: Request,
    ctx=authorize("customers.notes.manage"),
):
    customer = record(db, ctx.id, m.Customer, identifier, ctx, active=True)
    if body.sensitive:
        require(db, ctx, "customers.sensitive.manage")
        if not consent_active(db, ctx.id, customer.id, "OPTIONAL_DATA"):
            raise HTTPException(
                409, "Es necesario registrar el consentimiento para datos opcionales."
            )
    item = m.CustomerEntry(
        tenant_id=ctx.id,
        customer_id=customer.id,
        actor_id=ctx.identity.user.id,
        name=body.category,
        kind="NOTE",
        data=body.model_dump(),
    )
    return view(persist(db, ctx, request, item, "operations.customer_note_added"))


@router.get("/customers/{identifier}/consents")
def customer_consents(identifier: UUID, db: DB, ctx=authorize("customers.consents.manage")):
    return entries(db, ctx, identifier, notes=False)


@router.post("/customers/{identifier}/consents", status_code=201)
def add_consent(
    identifier: UUID,
    body: s.Consent,
    db: DB,
    request: Request,
    ctx=authorize("customers.consents.manage"),
):
    customer = record(db, ctx.id, m.Customer, identifier, ctx, active=True)
    item = m.CustomerEntry(
        tenant_id=ctx.id,
        customer_id=customer.id,
        actor_id=ctx.identity.user.id,
        name=body.type,
        kind=body.type,
        data=body.model_dump(),
    )
    return view(persist(db, ctx, request, item, "operations.customer_consent_recorded"))
