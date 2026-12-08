from collections import defaultdict
from datetime import date, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.database.base import utcnow
from app.dependencies.access import DB
from app.modules.audit.models import AuditLog
from app.modules.operations import models as o
from app.modules.operations.service import authorize, get_branch, record, require
from app.modules.pos import models as m
from app.modules.pos.router import router
from app.modules.pos.service import fail
from app.shared.documents import csv_export, pdf, xlsx_export

ExportFormat = Literal["json", "csv", "xlsx", "pdf"]


def report_branches(db, ctx, branch_id):
    if branch_id:
        return [get_branch(db, ctx, branch_id)]
    if len(ctx.branches) > 1:
        require(db, ctx, "financial_reports.consolidated")
    return ctx.branches


def export(db, ctx, format, headers, rows, name, *, inline=False):
    require(db, ctx, "sales.export")
    if format != "csv":
        require(db, ctx, "financial_reports.export_advanced")
    if format == "pdf":
        return pdf(
            [
                " | ".join("" if value is None else str(value) for value in row)
                for row in [headers, *rows]
            ],
            name,
            letter=True,
            inline=inline,
        )
    return (xlsx_export if format == "xlsx" else csv_export)(headers, rows, name)


def local_day(instant, branch):
    return instant.astimezone(ZoneInfo(branch.timezone)).date()


def sale_records(db, query, child, instant=None):
    source = query.with_only_columns(m.Sale.id).subquery()
    statement = select(child).join(source, child.sale_id == source.c.id)
    if instant is not None:
        statement = statement.where(instant.is_not(None))
    groups = defaultdict(list)
    for row in db.scalars(statement):
        groups[row.sale_id].append(row)
    return groups


def credit_ledger(db, ctx, branches, customer_id=None):
    by_id = {branch.id: branch for branch in branches}
    query = select(m.Sale).where(
        m.Sale.tenant_id == ctx.id,
        m.Sale.branch_id.in_(by_id),
        m.Sale.finalized_at.is_not(None),
    )
    if customer_id:
        query = query.filter_by(customer_id=customer_id)
    payments = sale_records(db, query, m.Payment, m.Payment.confirmed_at)
    deposits = sale_records(db, query, m.DepositApplication)
    refunds = sale_records(db, query, m.Refund)
    adjustments = sale_records(db, query, m.ReceivableAdjustment)
    changes = defaultdict(list)
    for row in db.scalars(
        select(AuditLog)
        .where(
            AuditLog.tenant_id == ctx.id,
            AuditLog.branch_id.in_(by_id),
            AuditLog.action.in_(("pos.due_changed", "pos.voided", "pos.cart_updated")),
        )
        .order_by(AuditLog.created_at, AuditLog.id)
    ):
        changes[row.record_id].append(row)
    for sale in db.scalars(query):
        branch = by_id[sale.branch_id]
        issued = sale.finalized_at
        initial_due = next(
            (
                date.fromisoformat(row.details["before"])
                for row in changes[sale.id]
                if row.action == "pos.due_changed"
            ),
            sale.due_on,
        )
        edits = [
            item
            for item in changes[sale.id]
            if item.action == "pos.cart_updated" and item.created_at > issued
        ]
        original_balance = (
            edits[0].details["before_minor"] if edits else sale.total_minor
        ) + sale.tip_minor
        paid_at_issuance = sum(
            row.amount_minor for row in payments[sale.id] if row.confirmed_at <= issued
        ) + sum(row.amount_minor for row in deposits[sale.id] if row.created_at <= issued)
        if not initial_due and paid_at_issuance >= original_balance:
            continue
        movements = [
            (issued, 0, sale.id, "SALE", original_balance, original_balance, sale.code),
            *(
                (
                    max(issued, row.confirmed_at),
                    1,
                    row.id,
                    "PAYMENT",
                    -row.amount_minor,
                    row.amount_minor,
                    row.reference or sale.code,
                )
                for row in payments[sale.id]
            ),
            *(
                (
                    max(issued, row.created_at),
                    1,
                    row.id,
                    "DEPOSIT",
                    -row.amount_minor,
                    row.amount_minor,
                    sale.code,
                )
                for row in deposits[sale.id]
            ),
            *(
                (row.created_at, 2, row.id, "REFUND", 0, row.amount_minor, sale.code)
                for row in refunds[sale.id]
            ),
            *(
                (
                    row.created_at,
                    2,
                    row.id,
                    "ADJUSTMENT",
                    row.amount_minor,
                    abs(row.amount_minor),
                    sale.code,
                )
                for row in adjustments[sale.id]
            ),
        ]
        for edit in edits:
            delta = edit.details["after_minor"] - edit.details["before_minor"]
            if delta:
                movements.append(
                    (edit.created_at, 2, edit.id, "CART_CHANGE", delta, abs(delta), sale.code)
                )
        for correction in db.scalars(
            select(m.FundCorrection).where(
                (m.FundCorrection.sale_id == sale.id) | (m.FundCorrection.target_sale_id == sale.id)
            )
        ):
            if correction.kind in {"PAYMENT_REVERSE", "PAYMENT_REASSIGN", "DEPOSIT_RELEASE"}:
                delta = (
                    -correction.amount_minor
                    if correction.target_sale_id == sale.id
                    else correction.amount_minor
                )
                movements.append(
                    (
                        correction.created_at,
                        2,
                        correction.id,
                        "FUND_CORRECTION",
                        delta,
                        correction.amount_minor,
                        sale.code,
                    )
                )
        for row in changes[sale.id]:
            if row.action == "pos.voided":
                remaining = sum(item[4] for item in movements if item[0] <= row.created_at)
                movements.append(
                    (
                        row.created_at,
                        3,
                        row.id,
                        "VOID",
                        -remaining,
                        remaining,
                        sale.code,
                    )
                )
            elif row.action == "pos.due_changed":
                movements.append((row.created_at, 3, row.id, "DUE_CHANGE", 0, 0, sale.code))
        yield sale, branch, initial_due, changes[sale.id], sorted(movements)


def due_at(initial_due, changes, branch, cut):
    return next(
        (
            date.fromisoformat(row.details["after"])
            for row in reversed(changes)
            if row.action == "pos.due_changed" and local_day(row.created_at, branch) <= cut
        ),
        initial_due,
    )


def balance_at(branch, cut, history):
    return sum(item[4] for item in history if local_day(item[0], branch) <= cut)


def aging_bucket(days):
    if days is None:
        return "UNDATED"
    if days <= 0:
        return "CURRENT"
    if days <= 30:
        return "DAYS_1_30"
    if days <= 60:
        return "DAYS_31_60"
    if days <= 90:
        return "DAYS_61_90"
    return "OVER_90"


@router.get("/reports/receivable-aging")
def aging(
    db: DB,
    branch_id: UUID | None = None,
    customer_id: UUID | None = None,
    cut: date | None = None,
    start: date | None = None,
    issued_from: date | None = None,
    due_until: date | None = None,
    min_balance: int = 0,
    max_balance: int | None = None,
    bucket: Literal["UNDATED", "CURRENT", "DAYS_1_30", "DAYS_31_60", "DAYS_61_90", "OVER_90"]
    | None = None,
    format: ExportFormat = "json",
    ctx=authorize("receivables.view"),
):
    if min_balance < 0 or (max_balance is not None and max_balance < min_balance):
        fail("Selecciona un rango de saldo válido.", 422)
    if start and cut and start > cut:
        fail("La fecha inicial debe preceder al corte.", 422)
    branches = report_branches(db, ctx, branch_id)
    if customer_id:
        record(db, ctx.id, o.Customer, customer_id, ctx)
    totals = defaultdict(lambda: defaultdict(int))
    customers = defaultdict(set)
    names = dict(
        db.execute(
            select(o.Customer.id, o.Customer.name).where(o.Customer.tenant_id == ctx.id)
        ).all()
    )
    items = []
    for sale, branch, initial_due, changes, history in credit_ledger(
        db, ctx, branches, str(customer_id) if customer_id else None
    ):
        cutoff = cut or local_day(utcnow(), branch)
        date_start = start or cutoff.replace(day=1)
        if date_start > cutoff:
            fail("La fecha inicial debe preceder al corte.", 422)
        due = due_at(initial_due, changes, branch, cutoff)
        days = (cutoff - due).days if due else None
        group = aging_bucket(days)
        value = balance_at(branch, cutoff, history)
        if (
            (issued_from and local_day(sale.finalized_at, branch) < issued_from)
            or (due_until and (due is None or due > due_until))
            or (bucket and group != bucket)
        ):
            continue
        summary = totals[sale.currency]
        summary["payments_minor"] += sum(
            item[5]
            for item in history
            if item[3] == "PAYMENT" and date_start <= local_day(item[0], branch) <= cutoff
        )
        if value <= 0 or value < min_balance or (max_balance is not None and value > max_balance):
            continue
        summary[group] += value
        summary["balance_minor"] += value
        summary["overdue_minor" if days is not None and days > 0 else "current_minor"] += value
        if days is not None and -7 <= days <= 0:
            summary["due_soon_count"] += 1
        if sale.customer_id:
            customers[sale.currency].add(sale.customer_id)
        items.append(
            {
                "id": sale.id,
                "code": sale.code,
                "branch": branch.name,
                "branch_id": branch.id,
                "customer": names.get(sale.customer_id),
                "currency": sale.currency,
                "issued_on": local_day(sale.finalized_at, branch),
                "due_on": due,
                "cut": cutoff,
                "days_overdue": days,
                "bucket": group,
                "balance_minor": value,
            }
        )
    items.sort(key=lambda row: (row["due_on"] or date.max, row["code"]))
    if format == "json":
        return {
            "items": items,
            "totals": [
                {"currency": currency, **values, "customer_count": len(customers[currency])}
                for currency, values in sorted(totals.items())
            ],
        }
    return export(
        db,
        ctx,
        format,
        [
            "Cuenta",
            "Sucursal",
            "Cliente",
            "Moneda",
            "Emisión",
            "Vencimiento",
            "Corte",
            "Días",
            "Rango",
            "Saldo (centavos)",
        ],
        [
            [
                row[key]
                for key in (
                    "code",
                    "branch",
                    "customer",
                    "currency",
                    "issued_on",
                    "due_on",
                    "cut",
                    "days_overdue",
                    "bucket",
                    "balance_minor",
                )
            ]
            for row in items
        ],
        "antiguedad-cuentas",
    )


@router.get("/customers/{identifier}/statement")
def statement(
    identifier: UUID,
    db: DB,
    start: date,
    end: date,
    branch_id: UUID | None = None,
    format: ExportFormat = "json",
    inline: bool = False,
    ctx=authorize("receivables.view"),
):
    if not start <= end <= start + timedelta(days=366):
        fail("Selecciona un período de hasta un año.", 422)
    require(db, ctx, "customers.view")
    customer = record(db, ctx.id, o.Customer, identifier, ctx)
    branches = report_branches(db, ctx, branch_id)
    totals = defaultdict(lambda: {"opening_minor": 0, "closing_minor": 0})
    vouchers = {}
    for row in db.scalars(
        ctx.query(m.Receipt).where(
            m.Receipt.branch_id.in_(branch.id for branch in branches),
            m.Receipt.kind == "ABO",
        )
    ):
        vouchers[row.snapshot.get("payment_id")] = row.id
    items = []
    for sale, branch, initial_due, changes, history in credit_ledger(
        db, ctx, branches, customer.id
    ):
        if local_day(sale.finalized_at, branch) > end:
            continue
        total = totals[sale.currency]
        for timestamp, order, document, kind, delta, amount, reference in history:
            day = local_day(timestamp, branch)
            if day > end:
                continue
            total["closing_minor"] += delta
            if day < start:
                total["opening_minor"] += delta
            else:
                items.append(
                    {
                        "date": day,
                        "timestamp": timestamp,
                        "order": order,
                        "sale_id": sale.id,
                        "code": sale.code,
                        "document_id": document,
                        "kind": kind,
                        "currency": sale.currency,
                        "branch": branch.name,
                        "due_on": due_at(initial_due, changes, branch, day),
                        "amount_minor": amount,
                        "change_minor": delta,
                        "reference": reference,
                        "receipt_id": vouchers.get(document),
                    }
                )
    items.sort(key=lambda row: (row["date"], row["timestamp"], row["order"], row["document_id"]))
    balances = {currency: values["opening_minor"] for currency, values in totals.items()}
    for item in items:
        currency = item["currency"]
        balances[currency] += item["change_minor"]
        item["balance_minor"] = balances[currency]
        item.pop("order")
    if format == "json":
        return {
            "customer": customer.name,
            "items": items,
            "totals": [
                {"currency": currency, **values} for currency, values in sorted(totals.items())
            ],
        }
    summary = [
        ["Estado de cuenta interno", customer.name, start, end],
        *[
            [
                currency,
                "Saldo inicial",
                total["opening_minor"],
                "Saldo final",
                total["closing_minor"],
            ]
            for currency, total in sorted(totals.items())
        ],
    ]
    return export(
        db,
        ctx,
        format,
        [
            "Fecha",
            "Cuenta",
            "Sucursal",
            "Operación",
            "Moneda",
            "Referencia",
            "Vencimiento",
            "Importe",
            "Variación",
            "Saldo",
        ],
        [
            *summary,
            *[
                [
                    row[key]
                    for key in (
                        "date",
                        "code",
                        "branch",
                        "kind",
                        "currency",
                        "reference",
                        "due_on",
                        "amount_minor",
                        "change_minor",
                        "balance_minor",
                    )
                ]
                for row in items
            ],
        ],
        "estado-de-cuenta",
        inline=inline,
    )
