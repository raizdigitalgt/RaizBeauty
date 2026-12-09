import csv
from datetime import date, datetime, time, timedelta
from io import StringIO
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import Response
from sqlalchemy import select

from app.database.base import utcnow
from app.dependencies.access import DB
from app.modules.appointments.service import idempotent
from app.modules.audit.service import audit
from app.modules.inventory import ledger as stock
from app.modules.inventory import models as m
from app.modules.inventory import schemas as s
from app.modules.operations.models import Material, Policy
from app.modules.operations.router import policy
from app.modules.operations.service import all_branches, authorize, branch_ids, get_branch, require
from app.modules.pos.models import Product, Sale
from app.modules.pos.reconciliation import reconcile_finance

router = APIRouter(prefix="/tenant/inventory", tags=["Inventario"])
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=12, max_length=100)]


def run(db, ctx, action, key, body, execute, target=None):
    return idempotent(
        db,
        ctx.id,
        ctx.identity.user.id,
        "inventory." + action,
        key,
        {"target": target, "body": body.model_dump(mode="json")},
        execute,
    )


def upsert(db, ctx, request, model, values, filters, action):
    row = db.scalar(ctx.query(model).filter_by(**filters))
    if row:
        for field, value in values.items():
            setattr(row, field, value)
    else:
        row = model(tenant_id=ctx.id, **values)
        db.add(row)
    stock.event(db, ctx, request, row, action)
    return stock.details(row)


@router.get("/catalog")
def catalog(db: DB, ctx=authorize("inventory.view")):
    allowed = branch_ids(ctx)
    products = [
        row
        for row in db.scalars(ctx.query(Product).order_by(Product.name))
        if not row.data.get("branches") or allowed.intersection(row.data["branches"])
    ]
    return {
        "entries": [stock.details(row) for row in db.scalars(ctx.query(m.CatalogEntry))],
        "products": [{"id": row.id, "name": row.name, "sku": row.sku} for row in products],
        "materials": [
            {"id": row.id, "name": row.name}
            for row in db.scalars(ctx.query(Material).order_by(Material.name))
        ],
        "items": [
            stock.details(row)
            for row in db.scalars(
                ctx.query(m.Item).where(m.Item.product_id.in_([product.id for product in products]))
            )
        ],
    }


@router.post("/catalog/entries")
def save_entry(
    body: s.CatalogInput, key: Key, db: DB, request: Request, ctx=authorize("inventory.configure")
):
    all_branches(ctx)
    values = body.model_dump()
    values["code"] = body.code.upper()
    return run(
        db,
        ctx,
        "catalog.entry",
        key,
        body,
        lambda: upsert(
            db,
            ctx,
            request,
            m.CatalogEntry,
            values,
            {"kind": body.kind, "code": values["code"]},
            "catalog.entry",
        ),
    )


@router.post("/catalog/items")
def save_item(
    body: s.ItemInput, key: Key, db: DB, request: Request, ctx=authorize("inventory.configure")
):
    all_branches(ctx)

    def execute():
        stock.scoped(db, ctx, Product, body.product_id)
        if body.material_id:
            stock.scoped(db, ctx, Material, body.material_id)
            other = db.scalar(ctx.query(m.Item).filter_by(material_id=body.material_id))
            if other and other.product_id != body.product_id:
                stock.conflict("El material ya está asociado con otro producto.")
        for identifier, kind in [
            (body.unit_id, "UNIT"),
            (body.category_id, "CATEGORY"),
            (body.brand_id, "BRAND"),
            *((unit, "UNIT") for unit in body.conversions),
        ]:
            if identifier:
                entry = stock.scoped(db, ctx, m.CatalogEntry, identifier)
                if entry.kind != kind or not entry.active:
                    stock.conflict("La referencia de catálogo no está activa o es incompatible.")
        current = db.scalar(ctx.query(m.Item).filter_by(product_id=body.product_id))
        if (
            current
            and (
                current.unit_id != body.unit_id
                or current.material_id != body.material_id
                or current.lot_required != body.lot_required
                or current.conversions != body.model_dump()["conversions"]
            )
            and db.scalar(ctx.query(m.StockMove).filter_by(item_id=current.id).limit(1))
        ):
            stock.conflict("Los movimientos históricos requieren conservar la unidad y referencia.")
        if body.unit_id in body.conversions:
            stock.conflict("La unidad base no necesita una conversión.")
        return upsert(
            db,
            ctx,
            request,
            m.Item,
            body.model_dump(),
            {"product_id": body.product_id},
            "catalog.item",
        )

    return run(db, ctx, "catalog.item", key, body, execute)


@router.get("/settings/{branch_id}/alerts")
def alert_settings(branch_id: str, db: DB, ctx=authorize("inventory.configure")):
    branch = get_branch(db, ctx, branch_id)
    row = policy(db, ctx.id, "branch:inventory:" + branch.id)
    return s.AlertPolicy.model_validate(row.data) if row else s.AlertPolicy()


@router.put("/settings/{branch_id}/alerts")
def save_alert_settings(
    branch_id: str,
    body: s.AlertPolicy,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.configure"),
):
    branch = get_branch(db, ctx, branch_id)

    def execute():
        from app.modules.inventory.automation import branch_recipients

        if not set(body.recipients or []).issubset(branch_recipients(db, ctx.id, branch.id)):
            stock.conflict("Los destinatarios deben ser usuarios activos del negocio.")
        name = "branch:inventory:" + branch.id
        return upsert(
            db,
            ctx,
            request,
            Policy,
            {"name": name, "data": body.model_dump()},
            {"name": name},
            "alerts.settings",
        )["data"]

    return run(db, ctx, "alerts.settings", key, body, execute, branch.id)


@router.get("/warehouses")
def warehouses(db: DB, ctx=authorize("inventory.view")):
    return [
        stock.details(row)
        for row in db.scalars(
            ctx.query(m.Warehouse)
            .where(m.Warehouse.branch_id.in_(branch_ids(ctx)))
            .order_by(m.Warehouse.name)
        )
    ]


@router.post("/warehouses")
def save_warehouse(
    body: s.WarehouseInput, key: Key, db: DB, request: Request, ctx=authorize("inventory.configure")
):
    branch = get_branch(db, ctx, body.branch_id)
    values = body.model_dump()
    values["code"] = body.code.upper()

    def execute():
        current = db.scalar(
            ctx.query(m.Warehouse).filter_by(branch_id=branch.id, code=values["code"])
        )
        if current and (not body.active or body.kind != current.kind):
            balance_ids = db.scalars(
                ctx.query(m.StockMove)
                .with_only_columns(m.StockMove.item_id)
                .filter_by(warehouse_id=current.id)
                .distinct()
            )
            if any(stock.totals(db, current, identifier)[0] for identifier in balance_ids):
                stock.conflict("El almacén debe quedar sin existencias antes de este cambio.")
        return upsert(
            db,
            ctx,
            request,
            m.Warehouse,
            values,
            {"branch_id": branch.id, "code": values["code"]},
            "warehouse.save",
        )

    return run(db, ctx, "warehouse.save", key, body, execute)


@router.get("/openings/{branch_id}")
def get_opening(branch_id: str, db: DB, ctx=authorize("inventory.view")):
    branch = get_branch(db, ctx, branch_id)
    row = db.scalar(ctx.query(m.Opening).filter_by(branch_id=branch.id))
    return stock.details(row) if row else None


@router.put("/openings/{branch_id}")
def save_opening(
    branch_id: str,
    body: s.OpeningInput,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.open"),
):
    branch = get_branch(db, ctx, branch_id)

    def execute():
        row = db.scalar(ctx.query(m.Opening).filter_by(branch_id=branch.id))
        if (row and (row.confirmed_at or body.version != row.version)) or (
            not row and body.version
        ):
            stock.conflict("La apertura cambió o ya está confirmada.")
        if body.effective_on != stock.local_day(branch):
            stock.conflict(
                "La fecha de apertura debe coincidir con el día operativo de la sucursal."
            )
        seen = set()
        for line in body.lines:
            warehouse = stock.warehouse(db, ctx, line.warehouse_id, branch.id)
            entry = stock.item(db, ctx, line.item_id, branch.id)
            stock.normalized_quantity(entry, line.quantity_milli, line.unit_id)
            identity = (warehouse.id, entry.id, line.lot_code)
            if identity in seen:
                stock.conflict("El borrador repite un producto y lote del mismo almacén.")
            seen.add(identity)
        if not row:
            row = m.Opening(
                tenant_id=ctx.id,
                branch_id=branch.id,
                currency=ctx.tenant.currency,
                actor_id=ctx.identity.user.id,
                version=0,
            )
            db.add(row)
        row.effective_on, row.note = body.effective_on, body.note
        row.lines = body.model_dump(mode="json")["lines"]
        row.version += 1
        stock.event(db, ctx, request, row, "opening.draft")
        return stock.details(row)

    return run(db, ctx, "opening.draft", key, body, execute, branch.id)


@router.post("/openings/{branch_id}/confirm")
def confirm_opening(
    branch_id: str,
    body: s.Confirmation,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.open"),
):
    branch = get_branch(db, ctx, branch_id)

    def execute():
        row = db.scalar(ctx.query(m.Opening).filter_by(branch_id=branch.id))
        if not row or row.confirmed_at or row.version != body.version:
            stock.conflict("La apertura cambió o ya está confirmada.")
        if row.effective_on != stock.local_day(branch) or row.currency != ctx.tenant.currency:
            stock.conflict("Actualiza la fecha y moneda del borrador antes de confirmar.")
        issues = reconcile_finance(db, ctx.id)["issues"]
        branch_sales = set(
            db.scalars(select(Sale.id).filter_by(tenant_id=ctx.id, branch_id=branch.id))
        )
        pending = [issue for issue in issues if issue.get("sale_id", issue["id"]) in branch_sales]
        if pending:
            stock.conflict(
                "La sucursal tiene incidencias financieras por revisar antes de la apertura."
            )
        for index, value in enumerate(row.lines):
            line = s.OpeningLine.model_validate(value)
            warehouse = stock.warehouse(db, ctx, line.warehouse_id, branch.id)
            stock.receive(
                db, ctx, warehouse, line, kind="OPENING", origin=row.id, key=index, note=body.note
            )
        row.confirmed_at, row.confirmed_by = utcnow(), ctx.identity.user.id
        row.version += 1
        stock.event(db, ctx, request, row, "opening.confirm", reason=body.note)
        return stock.details(row)

    return run(db, ctx, "opening.confirm", key, body, execute, branch.id)


@router.get("/stock")
def balances(branch_id: str, db: DB, ctx=authorize("inventory.view")):
    branch = get_branch(db, ctx, branch_id)
    rows = db.scalars(ctx.query(m.Warehouse).filter_by(branch_id=branch.id)).all()
    result = []
    for wh in rows:
        ids = db.scalars(
            ctx.query(m.StockMove)
            .with_only_columns(m.StockMove.item_id)
            .filter_by(warehouse_id=wh.id)
            .distinct()
        )
        for identifier in ids:
            quantity, value = stock.totals(db, wh, identifier)
            entry = stock.scoped(db, ctx, m.Item, identifier)
            product = stock.scoped(db, ctx, Product, entry.product_id)
            lots = []
            available = 0
            today = stock.local_day(branch)
            for lot_id, amount in stock.lots_on_hand(db, wh, identifier):
                lot = stock.scoped(db, ctx, m.Lot, lot_id) if lot_id else None
                expired = bool(lot and lot.expires_on and lot.expires_on < today)
                usable = not expired and not (lot and lot.blocked) and wh.kind != "QUARANTINE"
                available += amount if usable else 0
                lots.append(
                    {
                        "id": lot_id,
                        "code": lot.code if lot else None,
                        "expires_on": lot.expires_on if lot else None,
                        "quantity_milli": amount,
                        "expired": expired,
                        "available": usable,
                    }
                )
            reserved = stock.reserved_amount(db, wh, identifier)
            available = max(0, available - reserved)
            result.append(
                {
                    "warehouse_id": wh.id,
                    "warehouse": wh.name,
                    "item_id": identifier,
                    "product": product.name,
                    "sku": product.sku,
                    "quantity_milli": quantity,
                    "value_minor": value,
                    "available_milli": available,
                    "reserved_milli": reserved,
                    "quarantine_milli": quantity if wh.kind == "QUARANTINE" else 0,
                    "minimum_milli": entry.minimum_milli,
                    "lots": lots,
                    "below_minimum": available < entry.minimum_milli,
                }
            )
    return result


@router.post("/lots/{identifier}/status")
def lot_status(
    identifier: str,
    body: s.LotStatus,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.adjust"),
):
    all_branches(ctx)
    row = stock.scoped(db, ctx, m.Lot, identifier)

    def execute():
        row.blocked = body.blocked
        stock.event(db, ctx, request, row, "lot.status", blocked=body.blocked, reason=body.note)
        return stock.details(row)

    return run(db, ctx, "lot.status", key, body, execute, row.id)


def ledger_query(ctx, branch, warehouse_id, item_id, kind, start, end):
    statement = ctx.query(m.StockMove).filter_by(branch_id=branch.id)
    timezone = ZoneInfo(branch.timezone)
    if start and end and end < start:
        stock.conflict("El fin del intervalo debe ser posterior al inicio.")
    if start:
        statement = statement.where(
            m.StockMove.created_at >= datetime.combine(start, time.min, timezone)
        )
    if end and end < date.max:
        statement = statement.where(
            m.StockMove.created_at < datetime.combine(end + timedelta(days=1), time.min, timezone)
        )
    for field, value in (("warehouse_id", warehouse_id), ("item_id", item_id), ("kind", kind)):
        if value:
            statement = statement.filter_by(**{field: value})
    return statement.order_by(m.StockMove.created_at.desc(), m.StockMove.id.desc())


@router.get("/kardex")
def kardex(
    branch_id: str,
    db: DB,
    warehouse_id: str | None = None,
    item_id: str | None = None,
    kind: str | None = None,
    start: date | None = None,
    end: date | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    ctx=authorize("inventory.view"),
):
    branch = get_branch(db, ctx, branch_id)
    rows = list(
        db.scalars(
            ledger_query(ctx, branch, warehouse_id, item_id, kind, start, end)
            .offset(offset)
            .limit(limit)
        )
    )
    from app.modules.users.models import User

    names = dict(
        db.execute(
            select(User.id, User.name).where(User.id.in_({row.actor_id for row in rows}))
        ).all()
    )
    opening = db.scalar(ctx.query(m.Opening).filter_by(branch_id=branch.id))
    lot_codes = dict(
        db.execute(
            ctx.query(m.Lot)
            .with_only_columns(m.Lot.id, m.Lot.code)
            .where(m.Lot.id.in_({row.lot_id for row in rows if row.lot_id}))
        ).all()
    )
    warehouses = dict(
        db.execute(
            ctx.query(m.Warehouse)
            .with_only_columns(m.Warehouse.id, m.Warehouse.name)
            .filter_by(branch_id=branch.id)
        ).all()
    )
    return [
        {
            **stock.details(row),
            "recorded_at": row.created_at,
            "effective_at": opening.confirmed_at
            if opening and row.kind == "OPENING"
            else row.created_at,
            "actor_name": names.get(row.actor_id),
            "warehouse": warehouses.get(row.warehouse_id),
            "branch": branch.name,
            "lot_code": lot_codes.get(row.lot_id),
            "unit_cost_minor": (
                (2000 * abs(row.value_minor) + abs(row.quantity_milli))
                // (2 * abs(row.quantity_milli))
            ),
        }
        for row in rows
    ]


@router.post(
    "/reports/kardex.csv",
    response_class=Response,
    responses={
        200: {
            "content": {"text/csv": {"schema": {"type": "string"}}},
        }
    },
)
def kardex_csv(
    branch_id: str,
    db: DB,
    request: Request,
    warehouse_id: str | None = None,
    item_id: str | None = None,
    kind: str | None = None,
    start: date | None = None,
    end: date | None = None,
    ctx=authorize("inventory.reports"),
):
    require(db, ctx, "financial_reports.export_advanced")
    branch = get_branch(db, ctx, branch_id)
    output = StringIO()
    columns = [
        "created_at",
        "kind",
        "warehouse_id",
        "item_id",
        "lot_id",
        "origin_id",
        "quantity_milli",
        "value_minor",
        "balance_milli",
        "balance_minor",
        "currency",
    ]
    writer = csv.writer(output)
    writer.writerow(columns)
    for row in db.scalars(ledger_query(ctx, branch, warehouse_id, item_id, kind, start, end)):
        writer.writerow([getattr(row, key) for key in columns])
    audit(
        db,
        request,
        "inventory.kardex.export",
        "inventory_movements",
        actor=ctx.identity.user.id,
        tenant=ctx.id,
        branch=branch.id,
    )
    db.commit()
    return Response(
        output.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="kardex.csv"',
        },
    )
