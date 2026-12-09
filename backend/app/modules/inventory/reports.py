from collections import Counter
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import Query
from sqlalchemy import or_, select

from app.dependencies.access import DB
from app.modules.commercial.service import visible_permissions
from app.modules.inventory import ledger as stock
from app.modules.inventory import models as m
from app.modules.inventory import workflows as flow
from app.modules.inventory.router import balances, router
from app.modules.operations.service import authorize, get_branch, require
from app.modules.pos import models as p
from app.shared.api import required


@router.get("/reports/replenishment")
def replenishment(branch_id: str, db: DB, ctx=authorize("inventory.purchases")):
    branch = get_branch(db, ctx, branch_id)
    today = stock.local_day(branch)
    timezone = ZoneInfo(branch.timezone)
    cutoff = datetime.combine(today - timedelta(days=29), time.min, timezone)
    demand = Counter()
    for move in db.scalars(
        ctx.query(m.StockMove)
        .filter_by(branch_id=branch.id)
        .where(
            m.StockMove.created_at >= cutoff,
            m.StockMove.kind.in_(("DELIVERY", "CONSUMPTION")),
        )
    ):
        demand[move.warehouse_id, move.item_id] -= move.quantity_milli
    incoming = Counter()
    for row in db.scalars(
        ctx.query(m.Document)
        .filter_by(branch_id=branch.id, kind="PURCHASE")
        .where(m.Document.status.in_(("APPROVED", "PARTIAL")))
    ):
        for line in row.data["lines"]:
            incoming[row.data["warehouse_id"], line["item_id"]] += line[
                "quantity_milli"
            ] - row.data["received"].get(line["item_id"], 0)
    offers = {}
    permissions, _ = visible_permissions(db, ctx.id, ctx.permissions)
    if "tenant.inventory.suppliers" in permissions:
        for supplier in db.scalars(
            ctx.query(m.Supplier).filter_by(active=True).order_by(m.Supplier.code)
        ):
            for offer in supplier.data.get("catalog", ()):
                if offer["active"] and (
                    offer["item_id"] not in offers
                    or offer["lead_days"] < offers[offer["item_id"]][1]["lead_days"]
                ):
                    offers[offer["item_id"]] = (supplier, offer)
    result = []
    for row in balances(branch_id, db, ctx):
        if row["quarantine_milli"] or not row["minimum_milli"]:
            continue
        key = (row["warehouse_id"], row["item_id"])
        supplier, offer = offers.get(row["item_id"], (None, {}))
        days = offer.get("lead_days", 0)
        reorder = row["minimum_milli"] + (demand[key] * days + 29) // 30
        shortfall = reorder - row["available_milli"] - incoming[key]
        if shortfall > 0:
            result.append(
                {
                    "item_id": row["item_id"],
                    "product": row["product"],
                    "warehouse_id": row["warehouse_id"],
                    "warehouse": row["warehouse"],
                    "available_milli": row["available_milli"],
                    "pending_milli": incoming[key],
                    "demand_30d_milli": demand[key],
                    "lead_days": days,
                    "reorder_milli": reorder,
                    "suggested_milli": max(shortfall, offer.get("minimum_milli", 0)),
                    "supplier_id": supplier.id if supplier else None,
                }
            )
    return result


@router.get("/reports/summary")
def summary(
    branch_id: str,
    db: DB,
    start: date | None = None,
    end: date | None = None,
    ctx=authorize("inventory.reports"),
):
    branch = get_branch(db, ctx, branch_id)
    today = stock.local_day(branch)
    start, end = start or today.replace(day=1), end or today
    if not 0 <= (end - start).days <= 366:
        stock.conflict("Selecciona un intervalo de hasta 367 días.")
    timezone = ZoneInfo(branch.timezone)
    positions = balances(branch_id, db, ctx)
    movements = Counter()
    for move in db.scalars(ctx.query(m.StockMove).filter_by(branch_id=branch.id)):
        if start <= move.created_at.astimezone(timezone).date() <= end:
            movements[move.kind] += move.value_minor
    costs = Counter()
    line_sources = {}
    for row in db.scalars(ctx.query(m.Fulfillment).filter_by(branch_id=branch.id)):
        if row.kind in {"DELIVERY", "APPOINTMENT_SERVICE", "POS_SERVICE"}:
            line_sources[row.source_id] = row.snapshot
        if (
            start <= row.created_at.astimezone(timezone).date() <= end
            and row.kind != "PHYSICAL_RETURN"
        ):
            if row.snapshot.get("estimated_minor") is not None:
                costs["estimated_minor"] += row.snapshot["estimated_minor"]
            if row.snapshot.get("actual_minor") is None:
                costs["pending"] += 1
            else:
                costs["realized_minor"] += row.snapshot["actual_minor"]
    margin = Counter()
    for sale, line in db.execute(
        select(p.Sale, p.Line)
        .join(p.Line, p.Line.sale_id == p.Sale.id)
        .where(
            p.Sale.tenant_id == ctx.id,
            p.Sale.branch_id == branch.id,
            p.Sale.finalized_at.is_not(None),
            p.Sale.status != "VOIDED",
        )
    ):
        if not start <= sale.finalized_at.astimezone(timezone).date() <= end:
            continue
        estimate = line.quantity * line.snapshot.get("cost_minor", 0)
        margin["estimated_margin_minor"] += line.total_minor - estimate
        actual = line_sources.get(line.step_id or line.id, {}).get("actual_minor")
        if actual is None:
            margin["lines_without_real_cost"] += 1
        else:
            margin["recognized_sales_minor"] += line.total_minor
            margin["recognized_cost_minor"] += actual
            margin["observed_margin_minor"] += line.total_minor - actual
    aging = Counter()
    permissions, _ = visible_permissions(db, ctx.id, ctx.permissions)
    if "tenant.inventory.pay" in permissions:
        for payable in db.scalars(ctx.query(m.Payable).filter_by(branch_id=branch.id)):
            amount = flow.payable_view(db, payable, today)
            aging[amount["aging"]] += amount["balance_minor"]
    transit = Counter()
    for transfer in db.scalars(
        ctx.query(m.Document).filter_by(kind="TRANSFER", branch_id=branch.id)
    ):
        for chunk in transfer.data.get("transit", []):
            transit["quantity_milli"] += chunk["quantity_milli"]
            transit["value_minor"] += chunk["value_minor"]
    return {
        "currency": ctx.tenant.currency,
        "start": start,
        "end": end,
        "valuation_minor": sum(row["value_minor"] for row in positions),
        "below_minimum": sum(row["below_minimum"] for row in positions),
        "expired_lots": sum(lot["expired"] for row in positions for lot in row["lots"]),
        "movement_values_minor": dict(movements),
        "transit": dict(transit),
        "fulfillment_costs": dict(costs),
        "margin": dict(margin),
        "payables_aging_minor": dict(aging),
    }


@router.get("/documents/{identifier}/history")
def history(
    identifier: str,
    db: DB,
    limit: int = Query(100, ge=1, le=250),
    ctx=authorize("inventory.view"),
):
    row = stock.scoped(db, ctx, m.Document, identifier, branch=True)
    if row.destination_branch_id:
        get_branch(db, ctx, row.destination_branch_id)
    if row.kind == "PURCHASE":
        require(db, ctx, "inventory.purchases")
    if not flow.may_read_count(ctx, row):
        required(None)
    events = list(
        db.scalars(
            ctx.query(m.DocumentEvent)
            .filter_by(document_id=row.id, branch_id=row.branch_id)
            .order_by(m.DocumentEvent.version.desc())
            .limit(limit)
        )
    )
    movement_scopes = {row.branch_id, row.destination_branch_id} - {None}
    movements = db.scalars(
        ctx.query(m.StockMove)
        .where(
            m.StockMove.branch_id.in_(movement_scopes),
            or_(
                m.StockMove.origin_id == row.id,
                m.StockMove.origin_id.in_([event.id for event in events]),
            ),
        )
        .order_by(m.StockMove.created_at, m.StockMove.id)
    )
    document = flow.count_view(ctx, row)
    if row.kind == "COUNT" and row.data.get("mode") == "BLIND" and document["data"] is not row.data:
        return {"document": document, "events": [], "movements": []}
    return {
        "document": document,
        "events": [stock.details(event) for event in events],
        "movements": [stock.details(move) for move in movements],
    }


@router.get("/kardex/{identifier}/origin")
def movement_origin(identifier: str, db: DB, ctx=authorize("inventory.view")):
    movement = stock.scoped(db, ctx, m.StockMove, identifier, branch=True)
    if movement.kind == "OPENING":
        row = stock.scoped(db, ctx, m.Opening, movement.origin_id, branch=True)
        return {"kind": "OPENING", "id": row.id, "effective_on": row.effective_on}
    if movement.kind in {"PURCHASE", "SUPPLIER_RETURN", "TRANSFER_IN"}:
        event = required(db.scalar(ctx.query(m.DocumentEvent).filter_by(id=movement.origin_id)))
        return {"kind": movement.kind, "origin": history(event.document_id, db, 100, ctx)}
    if movement.kind in {"TRANSFER_OUT", "COUNT_IN", "COUNT_OUT"}:
        return {"kind": movement.kind, "origin": history(movement.origin_id, db, 100, ctx)}
    require(db, ctx, "inventory.fulfill")
    row = stock.scoped(db, ctx, m.Fulfillment, movement.origin_id, branch=True)
    return {"kind": row.kind, "origin": stock.details(row)}
