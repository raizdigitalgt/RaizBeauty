from collections import defaultdict
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import Depends, Request

from app.database.base import utcnow
from app.dependencies.access import DB
from app.modules.audit.service import audit
from app.modules.inventory import ledger as stock
from app.modules.inventory import models as m
from app.modules.inventory.historical import HistoricalFilters, authorized_branches, export_rows
from app.modules.inventory.router import router
from app.modules.operations.service import authorize, require
from app.modules.pos.models import FinancialAttachment


@router.get("/payables/{identifier}/history")
def payable_history(identifier: str, db: DB, ctx=authorize("inventory.pay")):
    row = stock.scoped(db, ctx, m.Payable, identifier, branch=True)
    return {"invoice": stock.details(row), "events": transactions(db, ctx, row, utcnow())}


def transactions(db, ctx, row, cutoff):
    entries = []
    payments = list(
        db.scalars(
            ctx.query(m.SupplierPayment)
            .filter_by(payable_id=row.id, branch_id=row.branch_id)
            .where(m.SupplierPayment.created_at <= cutoff)
        )
    )
    evidence = set(
        db.scalars(
            ctx.query(FinancialAttachment)
            .with_only_columns(FinancialAttachment.source_id)
            .filter_by(kind="INV_PAYMENT")
            .where(FinancialAttachment.source_id.in_(payment.id for payment in payments))
        )
    )
    entries.extend(
        {
            "id": payment.id,
            "kind": "PAYMENT",
            "recorded_at": payment.created_at,
            "amount_minor": payment.amount_minor,
            "reference": payment.reference,
            "method": payment.method,
            "has_attachment": payment.id in evidence,
        }
        for payment in payments
    )
    entries.extend(
        {
            "id": event.id,
            "kind": "CREDIT",
            "recorded_at": event.created_at,
            "amount_minor": event.data["amount_minor"],
            "reference": event.data["reference"],
            "has_attachment": False,
        }
        for event in db.scalars(
            ctx.query(m.DocumentEvent)
            .filter_by(document_id=row.document_id, branch_id=row.branch_id, action="vendor_credit")
            .where(
                m.DocumentEvent.created_at <= cutoff,
                m.DocumentEvent.data["payable_id"].as_string() == row.id,
            )
        )
    )
    return sorted(entries, key=lambda entry: (entry["recorded_at"], entry["id"]))


def supplier_statement(db, ctx, filters, supplier_id):
    branches = {branch.id: branch for branch in authorized_branches(db, ctx, filters.branch_ids)}
    cutoff = min(filters.cutoff, filters.recorded_through)
    invoices = ctx.query(m.Payable).where(
        m.Payable.branch_id.in_(branches), m.Payable.created_at <= cutoff
    )
    if supplier_id:
        invoices = invoices.filter_by(supplier_id=supplier_id)
    rows = []
    totals = defaultdict(
        lambda: {"total_minor": 0, "balance_minor": 0, "aging_minor": defaultdict(int)}
    )
    for invoice in db.scalars(invoices.order_by(m.Payable.created_at, m.Payable.id)):
        events = transactions(db, ctx, invoice, cutoff)
        settled = sum(entry["amount_minor"] for entry in events)
        balance = invoice.total_minor - settled
        branch = branches[invoice.branch_id]
        age = (cutoff.astimezone(ZoneInfo(branch.timezone)).date() - invoice.due_on).days
        bucket = next(
            label
            for bound, label in [
                (0, "CURRENT"),
                (30, "1-30"),
                (60, "31-60"),
                (90, "61-90"),
                (float("inf"), "90+"),
            ]
            if age <= bound
        )
        supplier = stock.scoped(db, ctx, m.Supplier, invoice.supplier_id)
        total = totals[invoice.currency]
        total["total_minor"] += invoice.total_minor
        total["balance_minor"] += balance
        total["aging_minor"][bucket] += balance
        rows.append(
            {
                "id": invoice.id,
                "branch": branch.name,
                "supplier": supplier.name,
                "invoice": invoice.invoice,
                "due_on": invoice.due_on.isoformat(),
                "currency": invoice.currency,
                "amount_minor": invoice.total_minor,
                "settled_minor": settled,
                "balance_minor": balance,
                "aging": bucket,
                "events": events,
            }
        )
    return {"cutoff": cutoff, "rows": rows, "total_by_currency": dict(totals)}


@router.get("/reports/supplier-statement")
def statement(
    db: DB,
    filters: Annotated[HistoricalFilters, Depends()],
    supplier_id: str | None = None,
    ctx=authorize("inventory.pay"),
):
    return supplier_statement(db, ctx, filters, supplier_id)


@router.post("/reports/supplier-statement/{format}")
def statement_export(
    format: Literal["csv", "xlsx", "pdf"],
    request: Request,
    db: DB,
    filters: Annotated[HistoricalFilters, Depends()],
    supplier_id: str | None = None,
    ctx=authorize("inventory.pay"),
):
    require(db, ctx, "financial_reports.export_advanced")
    report = supplier_statement(db, ctx, filters, supplier_id)
    columns = {
        "branch": "Sucursal",
        "supplier": "Proveedor",
        "invoice": "Factura",
        "due_on": "Vencimiento",
        "currency": "Moneda",
        "amount_minor": "Total",
        "settled_minor": "Aplicado",
        "balance_minor": "Saldo",
        "aging": "Antigüedad",
    }
    result = export_rows(ctx, "estado-proveedor", columns, report["rows"], format)
    audit(
        db,
        request,
        "inventory.supplier_statement.export",
        "inventory_payables",
        actor=ctx.identity.user.id,
        tenant=ctx.id,
        details={"format": format},
    )
    db.commit()
    return result
