from collections import defaultdict
from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Query, Request
from pydantic import AwareDatetime
from sqlalchemy import select

from app.dependencies.access import DB
from app.modules.operations import models as o
from app.modules.operations.service import authorize, get_branch, require
from app.modules.pos import models as m
from app.modules.pos import schemas as s
from app.modules.pos.checkout import receipt
from app.modules.pos.router import Key, execute, router
from app.modules.pos.service import event, fail, find, live_session, method, movement, scoped
from app.shared.api import required
from app.shared.documents import csv_export, pdf, xlsx_export
from app.shared.files import download_file, store_file


@router.get("/expenses")
@router.get("/other-income")
def ledger(
    db: DB,
    request: Request,
    branch_id: UUID,
    page: int = Query(1, ge=1),
    ctx=authorize("finance.view"),
):
    branch = get_branch(db, ctx, branch_id)
    kind = "EXPENSE" if request.url.path.endswith("/expenses") else "INCOME"
    return list(
        db.scalars(
            scoped(ctx, m.FinanceEntry)
            .filter_by(branch_id=branch.id, kind=kind)
            .order_by(m.FinanceEntry.created_at.desc(), m.FinanceEntry.id)
            .offset((page - 1) * 50)
            .limit(50)
        )
    )


@router.post("/expenses", status_code=201)
@router.post("/other-income", status_code=201)
def add_entry(
    body: s.Finance, db: DB, request: Request, key: Key, ctx=authorize("expenses.manage")
):
    branch = get_branch(db, ctx, body.branch_id)
    kind = "EXPENSE" if request.url.path.endswith("/expenses") else "INCOME"

    def save():
        config = method(db, ctx.id, branch.id, body.method)
        if config.requires_confirmation:
            fail("Selecciona un método que permita registro directo.", 422)
        session = (
            live_session(db, ctx, branch.id, body.cash_session_id, ctx.tenant.currency)
            if config.kind == "CASH"
            else None
        )
        value = -body.amount_minor if kind == "EXPENSE" else body.amount_minor
        row = m.FinanceEntry(
            tenant_id=ctx.id,
            branch_id=branch.id,
            actor_id=ctx.identity.user.id,
            session_id=session.id if session else None,
            currency=ctx.tenant.currency,
            kind=kind,
            amount_minor=value,
            data=body.model_dump(mode="json", exclude={"attachment", "amount_minor"}),
            file_id=store_file(db, ctx.id, body.attachment, "documents")
            if body.attachment
            else None,
        )
        db.add(row)
        db.flush()
        if session:
            movement(db, ctx, session, kind, value, row.id, body.note)
        event(db, request, ctx, row, "finance_recorded", amount_minor=value)
        return row

    return execute(db, ctx, "finance_" + kind.lower(), key, body, save)


@router.get("/finance/entries/{identifier}/attachment")
def file(identifier: UUID, db: DB, ctx=authorize("finance.view")):
    return download_file(db, ctx.id, required(find(db, ctx, m.FinanceEntry, identifier).file_id))


@router.post("/finance/entries/{identifier}/reverse")
def reverse(
    identifier: UUID,
    body: s.Reverse,
    db: DB,
    request: Request,
    key: Key,
    ctx=authorize("expenses.manage"),
):
    row = find(db, ctx, m.FinanceEntry, identifier)

    def save():
        if row.original_id or db.scalar(select(m.FinanceEntry.id).filter_by(original_id=row.id)):
            fail("El registro ya tiene una compensación.")
        session = (
            live_session(db, ctx, row.branch_id, body.cash_session_id, row.currency)
            if row.session_id
            else None
        )
        reversal = m.FinanceEntry(
            tenant_id=ctx.id,
            branch_id=row.branch_id,
            actor_id=ctx.identity.user.id,
            session_id=session.id if session else None,
            currency=row.currency,
            kind=row.kind,
            original_id=row.id,
            amount_minor=-row.amount_minor,
            data={**row.data, "note": body.reason},
        )
        db.add(reversal)
        db.flush()
        if session:
            movement(db, ctx, session, "FINANCE_REVERSAL", reversal.amount_minor, reversal.id)
        event(db, request, ctx, row, "finance_reversed", reversal_id=reversal.id)
        return reversal

    return execute(db, ctx, "finance_reverse", key, body, save, identifier)


def earnings_query(db, ctx, branch_id, own=False, tips=False):
    branch = get_branch(db, ctx, branch_id)
    query = scoped(ctx, m.Earning).filter_by(branch_id=branch.id)
    query = query.where(m.Earning.kind == "TIP" if tips else m.Earning.kind != "TIP")
    if own:
        worker = db.scalar(ctx.query(o.Employee).filter_by(membership_id=ctx.membership.id))
        query = (
            query.where(m.Earning.employee_id == worker.id)
            if worker
            else query.where(m.Earning.id.is_(None))
        )
    query = query.where(
        m.Earning.sale_id.in_(
            select(m.Sale.id).where(m.Sale.status.in_(["PAID", "REFUNDED", "PARTIALLY_REFUNDED"]))
        )
    )
    return query


@router.get("/commissions")
def commissions(
    db: DB, branch_id: UUID, employee_id: UUID | None = None, ctx=authorize("commissions.view_all")
):
    query = earnings_query(db, ctx, branch_id)
    if employee_id:
        query = query.filter_by(employee_id=str(employee_id))
    return earning_list(db, query)


def earning_list(db, query):
    return [
        {
            "id": row.id,
            "employee_id": row.employee_id,
            "sale_id": row.sale_id,
            "kind": row.kind,
            "amount_minor": row.amount_minor,
            "currency": row.currency,
            "settlement_id": row.settlement_id,
            "specialist": db.get(o.Employee, row.employee_id).name if row.employee_id else "Equipo",
            "snapshot": row.snapshot,
        }
        for row in db.scalars(query.order_by(m.Earning.created_at.desc()).limit(200))
    ]


@router.get("/commissions/my")
def my_commissions(db: DB, branch_id: UUID, ctx=authorize("commissions.view_own")):
    return earning_list(db, earnings_query(db, ctx, branch_id, own=True))


@router.get("/tips")
def tips(db: DB, branch_id: UUID, ctx=authorize("tips.settle")):
    return earning_list(db, earnings_query(db, ctx, branch_id, tips=True))


@router.get("/commission-settlements")
def settlements(db: DB, branch_id: UUID, ctx=authorize("commissions.view_all")):
    branch = get_branch(db, ctx, branch_id)
    return list(
        db.scalars(
            scoped(ctx, m.Settlement)
            .filter_by(branch_id=branch.id)
            .order_by(m.Settlement.created_at.desc())
            .limit(100)
        )
    )


@router.post("/commission-settlements", status_code=201)
@router.post("/tip-settlements", status_code=201)
def prepare(body: s.Settlement, db: DB, request: Request, key: Key, ctx=authorize("pos.view")):
    tips_only = request.url.path.endswith("tip-settlements")
    require(db, ctx, "tips.settle" if tips_only else "commissions.settle")
    branch = get_branch(db, ctx, body.branch_id)

    def save():
        config = method(db, ctx.id, branch.id, body.method)
        if config.requires_confirmation:
            fail("Selecciona un método de liquidación directa.", 422)
        identifiers = {str(item) for item in body.earning_ids}
        rows = list(
            db.scalars(
                earnings_query(db, ctx, branch.id, tips=tips_only).where(
                    m.Earning.id.in_(identifiers),
                    m.Earning.employee_id == str(body.employee_id),
                    m.Earning.settlement_id.is_(None),
                    m.Earning.currency == ctx.tenant.currency,
                )
            )
        )
        total = sum(row.amount_minor for row in rows)
        if len(rows) != len(identifiers) or total <= 0:
            fail("Los conceptos no están disponibles para liquidación.")
        row = m.Settlement(
            tenant_id=ctx.id,
            branch_id=branch.id,
            actor_id=ctx.identity.user.id,
            employee_id=str(body.employee_id),
            status="OPEN",
            currency=ctx.tenant.currency,
            snapshot={
                "entry_ids": sorted(identifiers),
                "amount_minor": total,
                "method": body.method,
                "cash_session_id": str(body.cash_session_id) if body.cash_session_id else None,
                "tips": tips_only,
            },
        )
        db.add(row)
        db.flush()
        event(db, request, ctx, row, "settlement_prepared", amount_minor=total)
        return row

    return execute(
        db, ctx, "tip_settlement" if tips_only else "commission_settlement", key, body, save
    )


@router.post("/commission-settlements/{identifier}/confirm")
def settle(identifier: UUID, db: DB, request: Request, key: Key, ctx=authorize("pos.view")):
    row = find(db, ctx, m.Settlement, identifier)
    tips_only = row.snapshot["tips"]
    require(db, ctx, "tips.settle" if tips_only else "commissions.settle")

    def save():
        if row.status != "OPEN":
            fail("La liquidación ya fue procesada.")
        identifiers = row.snapshot["entry_ids"]
        rows = list(
            db.scalars(
                earnings_query(db, ctx, row.branch_id, tips=tips_only).where(
                    m.Earning.id.in_(identifiers),
                    m.Earning.settlement_id.is_(None),
                    m.Earning.employee_id == row.employee_id,
                )
            )
        )
        if len(rows) != len(identifiers):
            fail("Algunos conceptos ya se liquidaron.")
        config = method(db, ctx.id, row.branch_id, row.snapshot["method"])
        if config.kind == "CASH":
            session = live_session(
                db, ctx, row.branch_id, row.snapshot["cash_session_id"], row.currency
            )
            movement(
                db,
                ctx,
                session,
                "TIP_PAYOUT" if tips_only else "COMMISSION_PAYOUT",
                -row.snapshot["amount_minor"],
                row.id,
            )
        for entry in rows:
            entry.settlement_id = row.id
        row.status = "CONFIRMED"
        receipt(db, ctx, row, "COM", {"currency": row.currency, **row.snapshot})
        event(
            db, request, ctx, row, "settlement_confirmed", amount_minor=row.snapshot["amount_minor"]
        )
        return row

    return execute(db, ctx, "settlement_confirm", key, None, save, identifier)


@router.get("/reports/sales")
@router.get("/reports/cash")
@router.get("/reports/expenses")
@router.get("/reports/receivables")
@router.get("/reports/commissions")
@router.get("/reports/profitability")
def reports(
    start: AwareDatetime,
    end: AwareDatetime,
    db: DB,
    request: Request,
    branch_id: Annotated[list[UUID] | None, Query(max_length=25)] = None,
    format: Literal["json", "csv", "xlsx", "pdf"] = "json",
    ctx=authorize("financial_reports.view"),
):
    if not start < end <= start + timedelta(days=366):
        fail("Selecciona un período de hasta un año.", 422)
    kind = request.url.path.rsplit("/", 1)[-1]
    permission = {
        "cash": "cash_register.audit",
        "expenses": "finance.view",
        "receivables": "receivables.view",
        "commissions": "commissions.view_all",
        "profitability": "finance.view",
    }.get(kind)
    if permission:
        require(db, ctx, permission)
    branches = (
        [get_branch(db, ctx, item) for item in dict.fromkeys(branch_id)]
        if branch_id
        else ctx.branches
    )
    if len(branches) != 1:
        require(db, ctx, "financial_reports.consolidated")
    result = []
    for branch in branches:
        sales = scoped(ctx, m.Sale).filter_by(branch_id=branch.id)
        totals = defaultdict(lambda: defaultdict(int))
        for row in db.scalars(sales):
            current = totals[row.currency]
            if row.finalized_at and start <= row.finalized_at < end and row.status != "VOIDED":
                current["sold_minor"] += row.total_minor
                current["discount_minor"] += row.discount_minor
                current["deposits_applied_minor"] += row.deposit_minor
                if kind == "profitability":
                    current["estimated_cost_minor"] += sum(
                        line.quantity * line.snapshot.get("cost_minor", 0)
                        for line in db.scalars(select(m.Line).filter_by(sale_id=row.id))
                    )
            if row.due_on and row.status == "CREDIT":
                current["receivable_minor"] += row.total_minor - row.paid_minor - row.deposit_minor
        pairs = db.execute(
            select(m.Payment, m.Sale.currency)
            .join(m.Sale, m.Payment.sale_id == m.Sale.id)
            .where(
                m.Sale.tenant_id == ctx.id,
                m.Sale.branch_id == branch.id,
                m.Payment.status == "CONFIRMED",
                m.Payment.confirmed_at >= start,
                m.Payment.confirmed_at < end,
            )
        )
        for payment, currency in pairs:
            totals[currency]["collected_minor"] += payment.amount_minor
            totals[currency]["method_" + payment.method] += payment.amount_minor
        for item, currency in db.execute(
            select(m.Refund, m.Sale.currency)
            .join(m.Sale, m.Refund.sale_id == m.Sale.id)
            .where(
                m.Sale.tenant_id == ctx.id,
                m.Sale.branch_id == branch.id,
                m.Refund.created_at >= start,
                m.Refund.created_at < end,
            )
        ):
            totals[currency]["refunded_minor"] += item.amount_minor
        if kind in {"commissions", "profitability"}:
            for item in db.scalars(
                scoped(ctx, m.Earning)
                .filter_by(branch_id=branch.id)
                .where(
                    m.Earning.created_at >= start,
                    m.Earning.created_at < end,
                    m.Earning.kind != "TIP",
                )
            ):
                totals[item.currency]["commission_minor"] += item.amount_minor
        if kind == "expenses":
            for item in db.scalars(
                scoped(ctx, m.FinanceEntry)
                .filter_by(branch_id=branch.id)
                .where(m.FinanceEntry.created_at >= start, m.FinanceEntry.created_at < end)
            ):
                totals[item.currency][item.kind.lower() + "_minor"] += (
                    abs(item.amount_minor) if not item.original_id else -abs(item.amount_minor)
                )
        if kind == "cash":
            for item in db.scalars(scoped(ctx, m.CashSession).filter_by(branch_id=branch.id)):
                if item.closed_at and start <= item.closed_at < end:
                    totals[item.currency]["difference_minor"] += item.closing["difference_minor"]
                if not item.closed_at:
                    totals[item.currency]["open_sessions"] += 1
        for currency, values in totals.items():
            if kind == "profitability":
                values["estimated_margin_minor"] = (
                    values["sold_minor"]
                    - values["refunded_minor"]
                    - values["estimated_cost_minor"]
                    - values["commission_minor"]
                )
            result.append({"branch": branch.name, "currency": currency, **values})
    if format == "json":
        return {"items": result, "start": start, "end": end}
    require(db, ctx, "sales.export")
    if format != "csv":
        require(db, ctx, "financial_reports.export_advanced")
    headers = ["Sucursal", "Moneda", "Indicador", "Valor"]
    lines = [
        [row["branch"], row["currency"], field, value]
        for row in result
        for field, value in row.items()
        if field not in {"branch", "currency"}
    ]
    lines.insert(0, [ctx.tenant.name, "", start.isoformat(), end.isoformat()])
    if format == "pdf":
        return pdf([" | ".join(map(str, row)) for row in [headers, *lines]], "informe-financiero")
    return (xlsx_export if format == "xlsx" else csv_export)(headers, lines, "informe-financiero")
