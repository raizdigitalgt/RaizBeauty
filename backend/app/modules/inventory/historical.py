from collections import Counter, defaultdict
from datetime import date
from typing import Annotated, Literal

from fastapi import Depends, Query, Request
from pydantic import AwareDatetime
from sqlalchemy import and_, case, func, select

from app.database.base import utcnow
from app.dependencies.access import DB
from app.modules.audit.service import audit
from app.modules.inventory import ledger as stock
from app.modules.inventory import models as m
from app.modules.inventory.router import kardex, router
from app.modules.operations.service import authorize, get_branch, require
from app.modules.pos.models import Product
from app.modules.pos.service import proportional
from app.shared.documents import csv_export, pdf, xlsx_export


class HistoricalFilters:
    def __init__(
        self,
        cutoff: AwareDatetime,
        start: AwareDatetime | None = None,
        recorded_through: AwareDatetime | None = None,
        branch_id: Annotated[list[str] | None, Query()] = None,
        warehouse_id: str | None = None,
        item_id: str | None = None,
        category_id: str | None = None,
        lot_id: str | None = None,
    ):
        self.cutoff = cutoff
        self.start = start
        self.recorded_through = recorded_through or utcnow()
        self.branch_ids = branch_id
        self.dimension = {
            "warehouse_id": warehouse_id,
            "item_id": item_id,
            "category_id": category_id,
            "lot_id": lot_id,
        }
        if (start and start > cutoff) or self.recorded_through > utcnow():
            stock.conflict("Revisa el orden del período y la fecha de registro.")


def authorized_branches(db, ctx, identifiers):
    if not identifiers or len(set(identifiers)) != 1:
        require(db, ctx, "financial_reports.consolidated")
    return (
        [get_branch(db, ctx, key) for key in dict.fromkeys(identifiers)]
        if identifiers
        else ctx.branches
    )


def historical_report(db, ctx, filters):
    branches = {
        branch.id: branch.name for branch in authorized_branches(db, ctx, filters.branch_ids)
    }
    move = m.StockMove
    effective = case((move.kind == "OPENING", m.Opening.confirmed_at), else_=move.created_at)
    grouping = (
        move.branch_id,
        move.warehouse_id,
        move.item_id,
        move.lot_id,
        move.currency,
        move.kind,
    )
    query = (
        select(
            *grouping,
            func.sum(move.quantity_milli),
            func.sum(move.value_minor),
            func.sum(case((effective < filters.start, move.quantity_milli), else_=0))
            if filters.start
            else func.sum(0),
            func.sum(case((effective < filters.start, move.value_minor), else_=0))
            if filters.start
            else func.sum(0),
        )
        .join(
            m.Opening,
            and_(m.Opening.tenant_id == move.tenant_id, m.Opening.branch_id == move.branch_id),
        )
        .join(m.Item, and_(m.Item.id == move.item_id, m.Item.tenant_id == move.tenant_id))
        .where(
            move.tenant_id == ctx.id,
            move.branch_id.in_(branches),
            effective <= filters.cutoff,
            move.created_at <= filters.recorded_through,
            effective <= filters.recorded_through,
        )
        .group_by(*grouping)
    )
    for field, value in filters.dimension.items():
        if value and field != "lot_id":
            column = m.Item.category_id if field == "category_id" else getattr(move, field)
            query = query.where(column == value)
    positions = {}
    for (
        branch,
        warehouse,
        item,
        lot,
        currency,
        kind,
        quantity,
        value,
        initial,
        initial_value,
    ) in db.execute(query):
        key = (branch, warehouse, item, lot, currency)
        if key not in positions:
            entry = stock.scoped(db, ctx, m.Item, item)
            wh = stock.scoped(db, ctx, m.Warehouse, warehouse, branch=True)
            product = stock.scoped(db, ctx, Product, entry.product_id)
            unit = stock.scoped(db, ctx, m.CatalogEntry, entry.unit_id)
            positions[key] = {
                "branch_id": branch,
                "branch": branches[branch],
                "warehouse_id": warehouse,
                "warehouse": wh.name,
                "item_id": item,
                "product": product.name,
                "sku": product.sku,
                "lot": stock.scoped(db, ctx, m.Lot, lot).code if lot else None,
                "lot_id": lot,
                "currency": currency,
                "unit": unit.name,
                "initial_milli": 0,
                "initial_minor": 0,
                "quantity_milli": 0,
                "value_minor": 0,
                "entries_milli": 0,
                "exits_milli": 0,
                "operations": {},
            }
        row = positions[key]
        change = quantity - initial
        row["operations"][kind] = {"quantity_milli": change, "value_minor": value - initial_value}
        row["initial_milli"] += initial
        row["initial_minor"] += initial_value
        row["quantity_milli"] += quantity
        row["value_minor"] += value
        row["entries_milli"] += max(change, 0)
        row["exits_milli"] += max(-change, 0)
    # Physical lots are tracked separately while the moving-average pool is at item and warehouse level.
    pools = defaultdict(list)
    for row in positions.values():
        pools[row["warehouse_id"], row["item_id"], row["currency"]].append(row)
    for members in pools.values():
        members.sort(key=lambda row: row["lot_id"] or "")
        for amount_key, quantity_key in (
            ("value_minor", "quantity_milli"),
            ("initial_minor", "initial_milli"),
        ):
            valuation = sum(row[amount_key] for row in members)
            weights = [row[quantity_key] for row in members]
            for row, allocated in zip(members, proportional(valuation, weights), strict=True):
                row[amount_key] = allocated
                if amount_key == "value_minor":
                    total_quantity = sum(weights)
                    row["average_cost_minor_per_unit"] = (
                        (2000 * valuation + total_quantity) // (2 * total_quantity)
                        if total_quantity
                        else None
                    )
    results = [
        row
        for row in positions.values()
        if not filters.dimension["lot_id"] or row["lot_id"] == filters.dimension["lot_id"]
    ]
    totals = Counter()
    comparisons = {}
    for row in results:
        totals[row["currency"]] += row["value_minor"]
        metrics = comparisons.setdefault(
            (row["branch_id"], row["currency"]),
            {
                "branch": row["branch"],
                "branch_id": row["branch_id"],
                "currency": row["currency"],
                "value_minor": 0,
                "purchase_minor": 0,
                "consumption_minor": 0,
                "product_cost_minor": 0,
                "adjustments_minor": 0,
                "return_minor": 0,
            },
        )
        metrics["value_minor"] += row["value_minor"]
        for column, kinds, sign in (
            ("purchase_minor", ("PURCHASE",), 1),
            ("consumption_minor", ("CONSUMPTION",), -1),
            ("product_cost_minor", ("DELIVERY",), -1),
            ("adjustments_minor", ("COUNT_IN", "COUNT_OUT"), 1),
            ("return_minor", ("RETURN", "SUPPLIER_RETURN"), 1),
        ):
            metrics[column] += sign * sum(
                row["operations"].get(kind, {}).get("value_minor", 0) for kind in kinds
            )
    return {
        "cutoff": filters.cutoff,
        "recorded_through": filters.recorded_through,
        "start": filters.start,
        "branches": branches,
        "filters": filters.dimension,
        "total_by_currency": dict(totals),
        "positions": results,
        "by_branch": list(comparisons.values()),
    }


@router.get("/reports/historical")
def historical(
    db: DB,
    filters: Annotated[HistoricalFilters, Depends()],
    ctx=authorize("inventory.reports"),
):
    return historical_report(db, ctx, filters)


def export_rows(ctx, title, fields, rows, format):
    if len(rows) > 5000 or (format == "pdf" and len(rows) > 500):
        stock.conflict("Reduce el período o los filtros para exportar este reporte.")
    headers = list(fields.values())
    values = [[row.get(key) for key in fields] for row in rows]
    if format == "csv":
        return csv_export(headers, values, title)
    if format == "xlsx":
        return xlsx_export(headers, values, title, typed=True)
    lines = [
        " | ".join(str(value) if value is not None else "—" for value in row) for row in values
    ]
    return pdf(
        lines, title, letter=True, report_header=[ctx.tenant.name, title, " | ".join(headers)]
    )


@router.post("/reports/historical/{format}")
def historical_export(
    format: Literal["csv", "xlsx", "pdf"],
    db: DB,
    request: Request,
    filters: Annotated[HistoricalFilters, Depends()],
    ctx=authorize("inventory.reports"),
):
    require(db, ctx, "financial_reports.export_advanced")
    report = historical_report(db, ctx, filters)
    fields = {
        "branch": "Sucursal",
        "warehouse": "Almacén",
        "product": "Producto",
        "lot": "Lote",
        "unit": "Unidad",
        "initial_milli": "Inicial (milésimas)",
        "entries_milli": "Entradas",
        "exits_milli": "Salidas",
        "quantity_milli": "Saldo (milésimas)",
        "value_minor": "Valor (menor)",
        "currency": "Moneda",
        "cutoff": "Fecha de corte",
    }
    response = export_rows(
        ctx,
        "existencias-historicas",
        fields,
        [{**row, "cutoff": filters.cutoff.isoformat()} for row in report["positions"]],
        format,
    )
    audit(
        db,
        request,
        "inventory.historical.export",
        "inventory_movements",
        actor=ctx.identity.user.id,
        tenant=ctx.id,
        details={"format": format, "branches": list(report["branches"])},
    )
    db.commit()
    return response


@router.post("/reports/kardex/{format}")
def export_kardex(
    format: Literal["csv", "xlsx", "pdf"],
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
    maximum = 500 if format == "pdf" else 5000
    rows = kardex(branch_id, db, warehouse_id, item_id, kind, start, end, 0, maximum + 1, ctx)
    fields = {
        "branch": "Sucursal",
        "warehouse": "Almacén",
        "item_id": "Artículo",
        "lot_code": "Lote",
        "effective_at": "Fecha efectiva",
        "recorded_at": "Registro",
        "kind": "Tipo",
        "quantity_milli": "Cantidad",
        "balance_milli": "Saldo",
        "unit_cost_minor": "Costo unitario",
        "value_minor": "Costo total",
        "balance_minor": "Valor",
        "currency": "Moneda",
        "actor_name": "Responsable",
        "origin_id": "Origen",
    }
    response = export_rows(ctx, "kardex", fields, rows, format)
    audit(
        db,
        request,
        "inventory.kardex.export",
        "inventory_movements",
        actor=ctx.identity.user.id,
        tenant=ctx.id,
        branch=branch_id,
        details={"format": format},
    )
    db.commit()
    return response
