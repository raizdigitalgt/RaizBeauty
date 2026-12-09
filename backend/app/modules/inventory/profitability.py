from collections import Counter, defaultdict
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import Depends, Request
from sqlalchemy import select

from app.dependencies.access import DB
from app.modules.audit.models import AuditLog
from app.modules.audit.service import audit
from app.modules.inventory import ledger as stock
from app.modules.inventory import models as m
from app.modules.inventory.historical import HistoricalFilters, authorized_branches, export_rows
from app.modules.inventory.router import router
from app.modules.operations.service import authorize, require
from app.modules.pos import models as p
from app.modules.pos.service import view_sale


def cohort(db, ctx, branches, start, cutoff, recorded):
    sales = list(
        db.scalars(
            ctx.query(p.Sale).where(
                p.Sale.branch_id.in_(branches),
                p.Sale.finalized_at >= start,
                p.Sale.finalized_at <= cutoff,
                p.Sale.status != "VOIDED",
            )
        )
    )
    ids = [sale.id for sale in sales]
    adjustments = {}
    for revision in db.scalars(
        ctx.query(AuditLog)
        .filter_by(action="pos.cart_updated")
        .where(AuditLog.record_id.in_(ids), AuditLog.created_at > recorded)
        .order_by(AuditLog.created_at, AuditLog.id)
    ):
        if "before_lines" in revision.details:
            adjustments.setdefault(revision.record_id, revision.details["before_lines"])
    refunds = Counter()
    for refund in db.scalars(
        select(p.Refund).where(p.Refund.sale_id.in_(ids), p.Refund.created_at <= recorded)
    ):
        for line in refund.snapshot.get("lines", []):
            refunds[refund.sale_id, line["id"]] += line["amount_minor"]
    commissions = Counter()
    for earning in db.scalars(
        ctx.query(p.Earning).where(
            p.Earning.sale_id.in_(ids),
            p.Earning.kind.in_(("COMMISSION", "ADJUSTMENT")),
            p.Earning.created_at <= recorded,
        )
    ):
        commissions[earning.sale_id, earning.line_id or earning.snapshot.get("line_id")] += (
            earning.amount_minor
        )
    return sales, adjustments, refunds, commissions


def profitability_report(db, ctx, filters, group_by):
    branches = {
        branch.id: branch.name for branch in authorized_branches(db, ctx, filters.branch_ids)
    }
    cutoff = min(filters.cutoff, filters.recorded_through)
    start = filters.start or cutoff - timedelta(days=30)
    if not timedelta(0) <= cutoff - start <= timedelta(days=366):
        stock.conflict("Elige un período de hasta 366 días.")
    sales, revisions, refunds, commissions = cohort(db, ctx, branches, start, cutoff, cutoff)
    fulfillments = {}
    returns = Counter()
    origin_ids = set()
    for row in db.scalars(
        ctx.query(m.Fulfillment).where(
            m.Fulfillment.branch_id.in_(branches),
            m.Fulfillment.created_at <= cutoff,
        )
    ):
        if row.kind == "PHYSICAL_RETURN":
            if row.snapshot.get("condition") == "SELLABLE":
                returns[row.snapshot["line_id"]] += row.snapshot.get("actual_minor", 0)
        else:
            fulfillments[row.source_id] = row
            origin_ids.add(row.id)
    movement_costs = defaultdict(list)
    for move in db.scalars(
        ctx.query(m.StockMove).where(
            m.StockMove.branch_id.in_(branches),
            m.StockMove.origin_id.in_(origin_ids),
            m.StockMove.created_at <= cutoff,
            m.StockMove.kind.in_(("DELIVERY", "CONSUMPTION")),
        )
    ):
        movement_costs[move.origin_id].append(move)
    rows = []
    categories = defaultdict(list)
    for sale in sales:
        lines = (
            revisions[sale.id]
            if sale.id in revisions
            else view_sale(db, sale, detail=True)["lines"]
        )
        for line in lines:
            line_id = line["id"]
            status = "PENDING"
            fulfillment = fulfillments.get(line.get("step_id") or line_id)
            movements = movement_costs.get(fulfillment.id, ()) if fulfillment else ()
            cost = None
            if movements:
                status, cost = "CONFIRMED", -sum(move.value_minor for move in movements)
            elif (
                fulfillment
                and fulfillment.snapshot.get("actual_minor") == 0
                and not fulfillment.snapshot.get("recipe")
            ):
                status, cost = "CONFIRMED", 0
            commission = commissions[sale.id, line_id]
            refund = refunds[sale.id, line_id]
            discount = line["discount_minor"]
            net = line["total_minor"] - refund
            if cost is not None:
                cost -= returns[line_id]
            row = {
                "sale_id": sale.id,
                "line_id": line_id,
                "branch": branches[sale.branch_id],
                "currency": sale.currency,
                "name": line["name"],
                "specialist_id": line.get("specialist_id"),
                "product_id": line.get("product_id"),
                "service_id": line.get("service_id"),
                "package": line.get("package_name"),
                "variant": line.get("variant_name"),
                "addons": line.get("addons", []),
                "gross_minor": line["total_minor"] + discount,
                "discount_minor": discount,
                "refund_minor": refund,
                "net_minor": net,
                "cost_status": status,
                "material_cost_minor": cost if not line.get("product_id") else 0,
                "product_cost_minor": cost if line.get("product_id") else 0,
                "commission_minor": commission,
                "contribution_minor": net - cost - commission if cost is not None else None,
                "movement_ids": [move.id for move in movements],
            }
            rows.append(row)
            key = {
                "branch": row["branch"],
                "service": row["service_id"],
                "product": row["product_id"],
                "specialist": row["specialist_id"],
                "package": row["package"],
            }[group_by]
            if key:
                categories[sale.currency, key].append(row)

    currencies = defaultdict(list)
    for row in rows:
        currencies[row["currency"]].append(row)
    expense = Counter()
    for entry in db.scalars(
        ctx.query(p.FinanceEntry)
        .filter_by(kind="EXPENSE")
        .where(
            p.FinanceEntry.branch_id.in_(branches),
            p.FinanceEntry.created_at >= start,
            p.FinanceEntry.created_at <= cutoff,
        )
    ):
        expense[entry.currency] += (
            -abs(entry.amount_minor) if entry.original_id else abs(entry.amount_minor)
        )
        currencies.setdefault(entry.currency, [])
    totals = {}
    for currency, members in currencies.items():
        result = aggregate(members)
        result["expense_minor"] = expense[currency]
        result["operating_minor"] = (
            result["contribution_minor"] - expense[currency]
            if result["contribution_minor"] is not None
            else None
        )
        totals[currency] = result
    return {
        "start": start,
        "cutoff": cutoff,
        "group_by": group_by,
        "rows": rows,
        "total_by_currency": totals,
        "groups": [
            {"currency": currency, "key": key, **aggregate(members)}
            for (currency, key), members in categories.items()
        ],
    }


def aggregate(rows):
    columns = (
        "gross_minor",
        "discount_minor",
        "refund_minor",
        "net_minor",
        "commission_minor",
        "product_cost_minor",
        "material_cost_minor",
    )
    totals = {column: sum(row[column] or 0 for row in rows) for column in columns}
    pending = sum(row["cost_status"] != "CONFIRMED" for row in rows)
    return {
        **totals,
        "pending_cost_lines": pending,
        "contribution_minor": sum(row["contribution_minor"] for row in rows)
        if not pending
        else None,
    }


def financial_access(db, ctx):
    require(db, ctx, "finance.view")


ProfitGroup = Literal["branch", "service", "product", "specialist", "package"]


@router.get("/reports/profitability")
def profitability(
    db: DB,
    filters: Annotated[HistoricalFilters, Depends()],
    group_by: ProfitGroup = "branch",
    ctx=authorize("inventory.reports"),
):
    financial_access(db, ctx)
    return profitability_report(db, ctx, filters, group_by)


@router.post("/reports/profitability/{format}")
def profitability_export(
    format: Literal["csv", "xlsx", "pdf"],
    db: DB,
    request: Request,
    filters: Annotated[HistoricalFilters, Depends()],
    group_by: ProfitGroup = "branch",
    ctx=authorize("inventory.reports"),
):
    financial_access(db, ctx)
    require(db, ctx, "financial_reports.export_advanced")
    report = profitability_report(db, ctx, filters, group_by)
    fields = {
        "branch": "Sucursal",
        "name": "Concepto",
        "gross_minor": "Bruto",
        "discount_minor": "Descuentos",
        "refund_minor": "Devoluciones",
        "net_minor": "Neto",
        "product_cost_minor": "Costo de producto",
        "material_cost_minor": "Materiales",
        "commission_minor": "Comisión",
        "cost_status": "Estado de costo",
        "contribution_minor": "Contribución",
        "currency": "Moneda",
    }
    response = export_rows(ctx, "rentabilidad", fields, report["rows"], format)
    audit(
        db,
        request,
        "inventory.profitability.export",
        "sales",
        actor=ctx.identity.user.id,
        tenant=ctx.id,
        details={"format": format},
    )
    db.commit()
    return response
