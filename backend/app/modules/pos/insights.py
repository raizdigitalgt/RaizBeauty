from collections import defaultdict
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import select

from app.database.base import utcnow
from app.dependencies.access import DB
from app.modules.appointments import models as a
from app.modules.audit.models import AuditLog
from app.modules.operations import models as o
from app.modules.operations.service import authorize, record, require
from app.modules.pos import models as m
from app.modules.pos.receivables import (
    ExportFormat,
    balance_at,
    credit_ledger,
    due_at,
    export,
    local_day,
    report_branches,
    sale_records,
)
from app.modules.pos.router import router
from app.modules.pos.service import fail, scoped, settlement_dates

FILTERED_SECTIONS = {
    "finance": "finance.view",
    "cash": "cash_register.audit",
    "credit": "receivables.view",
    "commission": "commissions.view_all",
    "tips": "tips.settle",
    "deposit": "appointments.deposits.view",
}


def available_sections(db, ctx):
    from fastapi import HTTPException

    result = set()
    for section, permission in FILTERED_SECTIONS.items():
        try:
            require(db, ctx, permission)
        except HTTPException as error:
            if error.status_code not in {402, 403}:
                raise
        else:
            result.add(section)
    return result


def branch_insights(db, ctx, branch, start, end, specialist, method, sections, currency):
    totals = defaultdict(int)
    timeline = defaultdict(lambda: defaultdict(int))
    groups = defaultdict(lambda: defaultdict(int))
    operations = []
    relevant_days = set()
    query = scoped(ctx, m.Sale).filter_by(branch_id=branch.id, currency=currency)
    if specialist:
        query = query.where(
            select(m.Line.id)
            .where(m.Line.sale_id == m.Sale.id, m.Line.specialist_id == specialist)
            .exists()
        )
    if method:
        query = query.where(
            select(m.Payment.id)
            .where(
                m.Payment.sale_id == m.Sale.id,
                m.Payment.method == method,
                m.Payment.status == "CONFIRMED",
            )
            .exists()
        )
    sales = {sale.id: sale for sale in db.scalars(query)}
    lines = sale_records(db, query, m.Line)
    payments = sale_records(db, query, m.Payment, m.Payment.confirmed_at)
    applications = sale_records(db, query, m.DepositApplication)
    refunds = sale_records(db, query, m.Refund)
    edits = defaultdict(list)
    for audit in db.scalars(
        select(AuditLog)
        .filter_by(tenant_id=ctx.id, branch_id=branch.id, action="pos.cart_updated")
        .where(AuditLog.record_id.in_(sales))
        .order_by(AuditLog.created_at, AuditLog.id)
    ):
        sale = sales[audit.record_id]
        if (
            sale.finalized_at
            and audit.created_at > sale.finalized_at
            and "before_lines" in audit.details
        ):
            edits[sale.id].append(audit)
    specialists = dict(
        db.execute(
            select(o.Employee.id, o.Employee.name).where(o.Employee.tenant_id == ctx.id)
        ).all()
    )

    def add(day, key, value):
        if start <= day <= end:
            totals[key] += value
            timeline[day][key] += value
            relevant_days.add(day)
            return True
        return False

    def operation(day, kind, reference, value):
        operations.append(
            {"date": day, "kind": kind, "reference": reference, "amount_minor": value}
        )

    for sale in sales.values():
        selected = [
            line for line in lines[sale.id] if not specialist or line.specialist_id == specialist
        ]
        net = sum(line.total_minor for line in selected)
        discount = sum(line.discount_minor for line in selected)
        if sale.finalized_at and sale.status != "VOIDED":
            issued = local_day(sale.finalized_at, branch)
            revisions = edits[sale.id]

            def pricing(snapshot):
                eligible = [
                    line
                    for line in snapshot
                    if not specialist or line["specialist_id"] == specialist
                ]
                return sum(line["total_minor"] for line in eligible), sum(
                    line["discount_minor"] for line in eligible
                )

            def post_sale(day, net_minor, discount_minor, kind):
                if add(day, "sales_net_minor", net_minor):
                    add(day, "sales_gross_minor", net_minor + discount_minor)
                    add(day, "discounts_minor", discount_minor)
                    if sale.due_on:
                        add(day, "credit_sales_minor", net_minor)
                    operation(day, kind, sale.code, net_minor)

            original = (
                pricing(revisions[0].details["before_lines"]) if revisions else (net, discount)
            )
            post_sale(issued, *original, "CREDIT_SALE" if sale.due_on else "SALE")
            for revision in revisions:
                before_net, before_discount = pricing(revision.details["before_lines"])
                after_net, after_discount = pricing(revision.details["after_lines"])
                if (after_net, after_discount) != (before_net, before_discount):
                    post_sale(
                        local_day(revision.created_at, branch),
                        after_net - before_net,
                        after_discount - before_discount,
                        "CART_CHANGE",
                    )
            if start <= issued <= end:
                for line in selected:
                    category = "products" if line.product_id else "services"
                    groups[category][line.snapshot["name"]] += line.total_minor
                    if line.specialist_id:
                        groups["specialists"][
                            specialists.get(line.specialist_id, "Especialista")
                        ] += line.total_minor
                    if "finance" in sections:
                        cost = line.quantity * line.snapshot.get("cost_minor", 0)
                        add(
                            issued,
                            "product_cost_minor" if line.product_id else "material_cost_minor",
                            cost,
                        )
        for item in payments[sale.id]:
            if method and item.method != method:
                continue
            day = local_day(item.confirmed_at, branch)
            if add(day, "collected_minor", item.amount_minor):
                groups["methods"][item.method] += item.amount_minor
                is_installment = bool(
                    sale.due_on and sale.finalized_at and item.confirmed_at > sale.finalized_at
                )
                if is_installment:
                    add(day, "installments_minor", item.amount_minor)
                if not item.session_id:
                    add(day, "electronic_minor", item.amount_minor)
                operation(
                    day,
                    "INSTALLMENT" if is_installment else "PAYMENT",
                    sale.code,
                    item.amount_minor,
                )
        for item in applications[sale.id]:
            if "deposit" in sections:
                day = local_day(item.created_at, branch)
                if add(day, "deposits_applied_minor", item.amount_minor):
                    operation(day, "DEPOSIT_APPLIED", sale.code, item.amount_minor)
        for item in refunds[sale.id]:
            if method and item.method != method:
                continue
            day = local_day(item.created_at, branch)
            if specialist:
                selected_ids = {line.id for line in selected}
                amount = sum(
                    line["amount_minor"]
                    for line in item.snapshot["lines"]
                    if line["id"] in selected_ids
                )
            else:
                amount = item.amount_minor
            if add(day, "refunds_minor", amount):
                operation(day, "REFUND", sale.code, amount)

    if "deposit" in sections and not specialist and not method:
        deposit_query = (
            select(a.Deposit)
            .join(a.Appointment, a.Appointment.id == a.Deposit.appointment_id)
            .where(
                a.Deposit.tenant_id == ctx.id,
                a.Appointment.branch_id == branch.id,
                a.Appointment.currency == currency,
            )
        )
        deposits = {item.id: item for item in db.scalars(deposit_query)}
        confirmed = {}
        refunded = {}
        returned = defaultdict(int)
        for change, recognition in db.execute(
            select(m.FundCorrection, m.DepositRecognition)
            .join(m.DepositRecognition, m.DepositRecognition.id == m.FundCorrection.recognition_id)
            .where(
                m.DepositRecognition.deposit_id.in_(deposits),
                m.FundCorrection.kind == "DEPOSIT_RETURN",
            )
        ):
            if local_day(change.created_at, branch) <= end:
                returned[recognition.deposit_id] += change.amount_minor
        for item in db.scalars(
            select(a.BookingEvent)
            .join(a.Appointment, a.Appointment.id == a.BookingEvent.appointment_id)
            .where(
                a.BookingEvent.tenant_id == ctx.id,
                a.Appointment.branch_id == branch.id,
                a.BookingEvent.kind.in_(("deposit_reviewed", "deposit_refund_recorded")),
            )
        ):
            if (
                item.details.get("status") == "CONFIRMED"
                and item.details.get("deposit") in deposits
            ):
                confirmed[item.details["deposit"]] = item.created_at
            if item.kind == "deposit_refund_recorded" and item.details.get("deposit") in deposits:
                refunded[item.details["deposit"]] = item.created_at
        applied = defaultdict(int)
        for application, correction in db.execute(
            select(m.DepositApplication, m.FundCorrection)
            .outerjoin(m.FundCorrection, m.FundCorrection.application_id == m.DepositApplication.id)
            .where(m.DepositApplication.deposit_id.in_(deposits))
        ):
            if local_day(application.created_at, branch) > end:
                continue
            if correction and local_day(correction.created_at, branch) <= end:
                applied[application.deposit_id] -= correction.amount_minor
        for application in db.scalars(
            select(m.DepositApplication).where(m.DepositApplication.deposit_id.in_(deposits))
        ):
            if local_day(application.created_at, branch) <= end:
                applied[application.deposit_id] += application.amount_minor
        for identifier, instant in confirmed.items():
            deposit = deposits[identifier]
            day = local_day(instant, branch)
            if add(day, "deposits_received_minor", deposit.amount_minor):
                operation(day, "DEPOSIT_RECEIVED", identifier, deposit.amount_minor)
            last = refunded.get(identifier)
            if day <= end and (last is None or local_day(last, branch) > end):
                totals["deposits_available_minor"] += (
                    deposit.amount_minor - applied[identifier] - returned[identifier]
                )
    for correction in db.scalars(
        select(m.FundCorrection).where(m.FundCorrection.sale_id.in_(sales))
    ):
        day = local_day(correction.created_at, branch)
        if correction.kind == "PAYMENT_REVERSE" and (
            not method or db.get(m.Payment, correction.payment_id).method == method
        ):
            add(day, "collected_minor", -correction.amount_minor)
        if correction.kind == "DEPOSIT_RELEASE" and "deposit" in sections:
            add(day, "deposits_applied_minor", -correction.amount_minor)

    if "credit" in sections:
        for sale, _, initial_due, changes, history in credit_ledger(db, ctx, [branch]):
            if sale.id not in sales:
                continue
            value = balance_at(branch, end, history)
            due = due_at(initial_due, changes, branch, end)
            totals["receivable_minor"] += value
            if due and due < end:
                totals["overdue_minor"] += value
            running = balance_at(branch, start - timedelta(days=1), history)
            deltas = defaultdict(int)
            for instant, _, _, _, delta, *_ in history:
                deltas[local_day(instant, branch)] += delta
            for index in range((end - start).days + 1):
                day = start + timedelta(days=index)
                running += deltas[day]
                timeline[day]["receivable_minor"] += running
                if running:
                    relevant_days.add(day)

    if "finance" in sections and not specialist:
        for item in db.scalars(
            scoped(ctx, m.FinanceEntry).filter_by(branch_id=branch.id, currency=currency)
        ):
            if method and item.data.get("method") != method:
                continue
            day = local_day(item.created_at, branch)
            amount = -abs(item.amount_minor) if item.original_id else abs(item.amount_minor)
            if add(
                day, "expenses_minor" if item.kind == "EXPENSE" else "other_income_minor", amount
            ):
                if item.kind == "EXPENSE":
                    groups["expenses"][item.data["category"]] += amount
                operation(day, item.kind, item.data["concept"], amount)

    settled_on = settlement_dates(db, ctx, branch.id)
    for item in db.scalars(scoped(ctx, m.Earning).filter_by(branch_id=branch.id)):
        is_tip = item.kind == "TIP"
        section = "tips" if is_tip else "commission"
        if (
            section not in sections
            or (specialist and item.employee_id != specialist)
            or item.sale_id not in sales
        ):
            continue
        day = local_day(item.created_at, branch)
        if day > end:
            continue
        metric = "tip" if is_tip else section
        add(day, metric + "_generated_minor", item.amount_minor)
        instant = settled_on.get(item.settlement_id)
        settlement_day = local_day(instant, branch) if instant else None
        if settlement_day is None or settlement_day > end:
            totals[metric + "_pending_minor"] += item.amount_minor
        else:
            add(settlement_day, metric + "_settled_minor", item.amount_minor)

    if "cash" in sections and not specialist and not method:
        sessions = scoped(ctx, m.CashSession).filter_by(branch_id=branch.id, currency=currency)
        for row in db.scalars(sessions):
            if local_day(row.created_at, branch) <= end and (
                not row.closed_at or local_day(row.closed_at, branch) > end
            ):
                totals["open_sessions"] += 1
            if row.closed_at:
                add(
                    local_day(row.closed_at, branch),
                    "cash_difference_minor",
                    row.closing["difference_minor"],
                )
        for item in db.scalars(
            scoped(ctx, m.Movement)
            .filter_by(branch_id=branch.id)
            .where(m.Movement.session_id.in_(sessions.with_only_columns(m.CashSession.id)))
        ):
            if item.kind.startswith("TRANSFER"):
                continue
            day = local_day(item.created_at, branch)
            add(
                day,
                "cash_in_minor" if item.amount_minor > 0 else "cash_out_minor",
                abs(item.amount_minor),
            )

    if {"finance", "commission"} <= sections and not method:
        for values in [totals, *(timeline[day] for day in relevant_days)]:
            contribution = (
                values.get("sales_net_minor", 0)
                - values.get("refunds_minor", 0)
                - values.get("material_cost_minor", 0)
                - values.get("product_cost_minor", 0)
                - values.get("commission_generated_minor", 0)
            )
            values["estimated_margin_minor"] = contribution
            if values.get("sales_net_minor"):
                values["margin_bps"] = contribution * 10000 // values["sales_net_minor"]
            values["estimated_operating_minor"] = (
                contribution + values.get("other_income_minor", 0) - values.get("expenses_minor", 0)
            )
    return {
        "branch": branch.name,
        "branch_id": branch.id,
        "timezone": branch.timezone,
        "currency": currency,
        "totals": dict(totals),
        "series": [{"date": day, **timeline[day]} for day in sorted(relevant_days)],
        "groups": {key: dict(values) for key, values in groups.items()},
        "operations": sorted(operations, key=lambda item: item["date"], reverse=True),
    }


@router.get("/finance/dashboard")
def dashboard(
    db: DB,
    start: date | None = None,
    end: date | None = None,
    branch_id: UUID | None = None,
    specialist_id: UUID | None = None,
    payment_method: str | None = None,
    daily: bool = False,
    format: ExportFormat = "json",
    ctx=authorize("financial_reports.view"),
):
    branches = report_branches(db, ctx, branch_id)
    sections = available_sections(db, ctx)
    specialist = record(db, ctx.id, o.Employee, specialist_id, ctx).id if specialist_id else None
    data = []
    for branch in branches:
        last = end or local_day(utcnow(), branch)
        first = last if daily else start or last.replace(day=1)
        if not first <= last <= first + timedelta(days=366):
            fail("Selecciona un período de hasta un año.", 422)
        sources = [m.Sale]
        for section, model in (
            ("deposit", a.Appointment),
            ("finance", m.FinanceEntry),
            ("cash", m.CashSession),
        ):
            if section in sections:
                sources.append(model)
        currencies = {ctx.tenant.currency}
        for model in sources:
            currencies.update(
                db.scalars(
                    ctx.query(model)
                    .filter_by(branch_id=branch.id)
                    .with_only_columns(model.currency)
                    .distinct()
                )
            )
        for currency in sorted(currencies):
            row = branch_insights(
                db, ctx, branch, first, last, specialist, payment_method, sections, currency
            )
            row.update(start=first, end=last)
            if not daily:
                length = (last - first).days + 1
                previous = branch_insights(
                    db,
                    ctx,
                    branch,
                    first - timedelta(days=length),
                    first - timedelta(days=1),
                    specialist,
                    payment_method,
                    sections,
                    currency,
                )
                row["previous"] = previous["totals"]
                row.pop("operations")
            data.append(row)
    if format == "json":
        return {"items": data}
    headers = ["Sucursal", "Moneda", "Fecha", "Indicador", "Valor"]
    rows = [
        [row["branch"], row["currency"], point["date"], key, value]
        for row in data
        for point in row["series"]
        for key, value in point.items()
        if key != "date"
    ]
    return export(db, ctx, format, headers, rows, "dashboard-financiero")
